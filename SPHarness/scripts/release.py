#!/usr/bin/env python3
"""Create a release: determine tag, run the project's release step, commit, tag, push.

Usage::

    python SPHarness/scripts/release.py --dry-run
    python SPHarness/scripts/release.py --tag <tag> --head <sha>
    python SPHarness/scripts/release.py --state <tag>
    python SPHarness/scripts/release.py --wait <tag>

Both runs first read, from the main checkout, the project's base (the
setting ``base_branch`` of ``.sph/settings.json``) and its release step, the
brick ``scripts/project/release.sh`` (``bricks.py``): settings that cannot
give the base stop the release (``bad project settings``, exit 2), and so
does a project with no such brick (``no release step``, exit 1), before
anything else.
Then both refuse unless the checkout is on the base. They pull, re-render
the main checkout's agents (the pull may have brought newer templates; when
``SPHarness/`` is a submodule, its files are first brought to the commit that
the project records, or left as they are, with a warning on stderr, when they
hold work: the tree is then unclean; a submodule that could not be filled
leaves the tree clean, and the release goes on with the warning),
and refuse a dirty tree or commits on the base that ``origin`` does not
have (the release would publish them).

The dry run prints the tag and the ``HEAD`` it would release, and what the
release step will do: the project's optional brick
``scripts/project/release_dry_run.sh <version>``, run from the main
checkout with its output captured, says it in a few lines (``release_step``,
present only when it printed something). Its exit 1, or any code but 0 and
2, is ``the release step would refuse``, its output as the detail (the
brick and its exit code when it printed nothing); its exit
2, or a brick that cannot start, is ``the release step's dry run failed``.
Either refuses the dry run. The real run does not run it. The real
run takes both back and releases only when the pull left them unchanged,
so the user approves exactly what is published. It runs the release step,
``release.sh <version>`` from the main checkout, which leaves the project's
version change in the working tree. The step may run long, so the base is
then compared with the approved commit again, here and on origin: when a
commit reached either, when the checkout left the base, or when origin cannot
be asked, nothing is released, and what the step wrote is set aside in one stash entry that names the tag,
which the ``detail`` gives. Else it stages everything the step changed
(the tree was clean), commits it when there is something, and pushes that
commit, by its id, on the base and under the tag together: origin takes both or
neither. A commit that slipped in before it, after the comparison, publishes
nothing: what is pushed is the approved commit, or the version commit made on
it. A push that ends on an error is a failure only when origin does not say
that the tag is there: the connection may drop once origin took it. The tag is
then made here too, or a warning on stderr says why not. After the push it checks
that the remote tag points at the released commit, and reads the remote base.
Origin took the push: one of the two that cannot be read is ``unknown: GitHub
could not be reached`` in the ``checks``, and the release is made. The step's
output is captured: stdout stays one JSON object.

A real run stopped from outside (a time limit) prints nothing: ``--state
<tag>`` then reads, on the base of the settings and changing nothing, what
that release left: ``{"tag", "state"}``, ``state`` as below.

``--wait <tag>`` says what became of the publication: what the project's
workflows did on the tag that was pushed. It is a command of its own, since the
release step may already take most of the time that a command may last; it
changes nothing, and can be run again. It reads every run of the tag, every
15 seconds, until all have ended, then answers, exit 0,
``{"tag", "workflow", "runs": [{"name", "state", "url"}], "expected": [<file>],
"without_run": [<file>], "unread": [{"file", "why"}]}``. The runs are those of
the commit that the tag names on origin, or here when origin cannot be asked: the
name may have been used before. A newer run of a workflow replaces the older one.
``workflow`` is:

- ``passed``: one run at least succeeded, and the others too, or were skipped
  or neutral; ``skipped``: they all were, nothing ran; ``failed``: another end;
- ``none``: GitHub showed no run in 2 minutes, and no workflow file starts on
  this tag, but for those of ``unread``; ``not started``: it showed none,
  though the files of ``expected`` start on this tag;
- ``unavailable``: GitHub gave no usable answer for 2 minutes; ``pending``: not
  ended after 50 minutes.

``expected`` are the workflow files that start on this tag, read in the tagged
commit once the watch is over: they never shorten it. ``without_run`` are those
that had no run when it ended, whatever became of the others; empty when a run
has no name, since it may be any of them. ``unread`` is what could not be read
of the files, with the reason; its ``file`` is their directory when the cause is
not one file's. The three are empty on ``unavailable``: nothing is read. This
reading needs PyYAML: ``--wait`` alone re-runs on the tree's harness interpreter
(``harness_env.reach``), and goes on without it when there is none.

Output: JSON. Dry run: ``{"dry_run": true, "tag", "version", "head", "release_step"?}``.
Real run: ``{"status": "released", "tag", "version", "checks"}``,
``checks`` being ``{"tag_on_origin", "base_on_origin"}``.
A refusal or a failure: ``{"error", "detail"}``; once the real run has
started changing things, also ``tag`` and ``state`` (what a partial
release left behind).

Exit codes: 0 = done; 1 = refused or failed; 2 = bad arguments or bad
project settings.
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from time import monotonic, sleep
from typing import Any

import bricks  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import pr_ready  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from utils import get_current_branch, get_main_worktree, last_line, output_json, run, run_git, time_limit


class ReleaseError(Exception):
    """A refusal or a failed git command; ``detail`` says why."""

    def __init__(self, error: str, detail: str = "") -> None:
        super().__init__(error)
        self.error = error
        self.detail = detail


def _base_changed(base: str, detail: str) -> ReleaseError:
    """The refusal of a base that is no longer the approved one, before or after the release step: the release agent
    acts on its words."""
    return ReleaseError(f"{base} changed since the approved dry run; nothing was released", detail)


def _git(args: list[str]) -> str:
    result = run_git(args, check=False)
    if result.returncode != 0:
        raise ReleaseError(f"git {' '.join(args)} failed", (result.stderr or result.stdout).strip())
    return result.stdout.strip()


def determine_next_tag() -> str:
    """Find the next release tag for today using local git tags."""
    today = datetime.now().strftime("%Y.%m.%d")

    result = run_git(["tag", "--list", f"v{today}.*"], check=False)

    existing = []
    for line in result.stdout.strip().split("\n"):
        tag = line.strip()
        if tag.startswith(f"v{today}."):
            idx_str = tag.replace(f"v{today}.", "")
            try:
                existing.append(int(idx_str))
            except ValueError:
                pass

    if not existing:
        return f"v{today}.0"
    return f"v{today}.{max(existing) + 1}"


def read_base(main_dir: Path) -> str:
    """The base the settings of the main checkout ``main_dir`` give, read as every script reads it
    (``task_base.setting``: not shaped like one of the project's task branches, so the prefix is read too). Raises
    :class:`project_settings.SettingsError` when the tracked file cannot give it."""
    return task_base.setting(main_dir, task_names.names(main=main_dir))


def read_project(main_dir: Path) -> tuple[str, Path]:
    """The base of the main checkout ``main_dir`` (:func:`read_base`) and its release step, the brick.

    Raises :class:`ReleaseError` when there is no brick.
    """
    base = read_base(main_dir)
    step = bricks.find(main_dir, bricks.RELEASE)
    if step is None:
        raise ReleaseError(
            "no release step",
            f"{bricks.path(main_dir, bricks.RELEASE)} does not exist: the project's script that writes the version of "
            "the release in its files (SPHarness/docs/project-scripts.md)",
        )
    return base, step


def _run_brick(brick: Path, version: str, main_dir: Path, error: str) -> tuple[int, str]:
    """Run ``brick`` with ``version`` from ``main_dir``, its output captured: its exit code and its output, stdout then
    stderr, each stripped, the empty ones dropped. A brick that cannot start raises ``error``."""
    try:
        result = bricks.run(brick, version, tree=main_dir, capture=True)
    except OSError as exc:
        raise ReleaseError(error, f"{brick} could not run: {exc}") from None
    return result.returncode, "\n".join(part.strip() for part in (result.stdout, result.stderr) if part.strip())


def _failed(brick: Path, code: int, output: str) -> str:
    return f"{brick} failed (exit {code})" + (f": {output}" if output else "")


def run_step(step: Path, version: str, main_dir: Path) -> None:
    """Run the release step with ``version`` from ``main_dir``, its output captured; a failure raises."""
    code, output = _run_brick(step, version, main_dir, "the release step failed")
    if code != 0:
        raise ReleaseError("the release step failed", _failed(step, code, output))


def dry_run_step(version: str, main_dir: Path) -> str | None:
    """What the release step will do with ``version``, in the words of the project's optional dry-run brick.

    ``None`` without the brick, or when it printed nothing. Its exit 2, or a
    brick that cannot start, raises ``the release step's dry run failed``;
    any other code but 0 raises ``the release step would refuse``, its
    output as the detail, or, when it printed nothing, the brick and its
    exit code: the user is always told which file refused.
    """
    brick = bricks.find(main_dir, bricks.RELEASE_DRY_RUN)
    if brick is None:
        return None
    failed = "the release step's dry run failed"
    code, output = _run_brick(brick, version, main_dir, failed)
    if code == 2:
        raise ReleaseError(failed, _failed(brick, code, output))
    if code != 0:
        raise ReleaseError("the release step would refuse", output or _failed(brick, code, output))
    return output or None


def render_agents_after_pull() -> None:
    """Re-render the main checkout's agents; warn on failure, never stop the release.

    In a process of its own: this one loaded its modules before the pull, and
    the pulled renderer may need the pulled ones.
    """
    main_dir = get_main_worktree()
    script = main_dir / "SPHarness" / "scripts" / "render_agents.py"
    try:
        command = [harness_env.python(main_dir), str(script), "--work-dir", str(main_dir)]
        result = run(command, check=False, cwd=str(main_dir))
        why = last_line(result) if result.returncode != 0 else None
    except harness_env.Missing as exc:
        why = str(exc)
    if why is not None:
        print(f"warning: agent render failed ({why}); run python SPHarness/scripts/render_agents.py", file=sys.stderr)


def _require_base(base: str) -> None:
    """Refuse a checkout off ``base``."""
    branch = get_current_branch()
    if branch != base:
        raise ReleaseError(f"Must be on {base} branch, currently on {branch}")


def prepare(base: str) -> tuple[str, str]:
    """Refuse a checkout off ``base``; pull, render, refuse an unsafe tree; return the next tag and ``HEAD``."""
    _require_base(base)
    main_dir = get_main_worktree()
    _git(["pull"])
    if harness_submodule.is_submodule(main_dir):
        harness = harness_submodule.update(main_dir)
        if harness is not None and not harness.done:
            print(f"warning: {harness.text}", file=sys.stderr)
    render_agents_after_pull()
    status = _git(["status", "--porcelain"])
    if status:
        raise ReleaseError("the working tree is not clean", status)
    unpushed = _git(["log", "--oneline", f"origin/{base}..{base}"])
    if unpushed:
        raise ReleaseError(f"{base} has commits that origin does not have; the release would publish them", unpushed)
    return determine_next_tag(), _git(["rev-parse", "HEAD"])


# What the state says of the tag on origin when origin could not be asked: never that it was not pushed.
REMOTE_UNKNOWN = "unknown: GitHub could not be reached"


def _remote_sha(ref: str) -> str | None:
    """The commit ``ref`` points at on origin; ``""`` when origin has no such ref, ``None`` when it could not be
    asked."""
    result = run_git(["ls-remote", "origin", ref], check=False)
    if result.returncode != 0:
        return None
    return result.stdout.split()[0] if result.stdout.strip() else ""


def state(tag: str, base: str) -> dict[str, str]:
    """What a partial release left behind, read without changing anything. ``remote_tag`` is the tag's commit on
    origin, empty when origin said it has none, :data:`REMOTE_UNKNOWN` when origin could not be asked."""
    remote_tag = _remote_sha(f"refs/tags/{tag}")
    return {
        "status": run_git(["status", "--short"], check=False).stdout.strip(),
        "unpushed": run_git(["log", "--oneline", f"origin/{base}..{base}"], check=False).stdout.strip(),
        "local_tag": run_git(["tag", "--list", tag], check=False).stdout.strip(),
        "remote_tag": REMOTE_UNKNOWN if remote_tag is None else remote_tag,
    }


def _last_stash() -> str:
    """The commit of the last stash entry; empty without one."""
    return run_git(["rev-parse", "--quiet", "--verify", "--short", "refs/stash"], check=False).stdout.strip()


def _set_aside(tag: str) -> str:
    """Put what the release step wrote in one stash entry that names ``tag``, never erased: the step may last an hour,
    and the user may have written in the same checkout meanwhile. The line that says where it went; empty when the
    step changed nothing."""
    if not _git(["status", "--porcelain"]):
        return ""
    message = f"what the release step of {tag} wrote"
    before = _last_stash()
    result = run_git(["stash", "push", "--include-untracked", "-m", message], check=False)
    entry = _last_stash()
    # It may also succeed and take nothing: a submodule whose files are not at the recorded commit.
    if result.returncode != 0 or entry == before:
        why = (result.stderr or result.stdout).strip()
        return f"changes are still in the working tree, which git stash did not take: {why}"
    return (
        f'what the release step wrote is set aside in the stash entry {entry}, "{message}"; once you have looked at it, '
        f"find its number <n> with git stash list --format='%gd %h %gs', then remove it with git stash drop stash@{{<n>}}"
    )


def check_base(tag: str, base: str, head: str) -> None:
    """Refuse when the checkout left ``base``, when ``base`` is no longer at the approved ``head``, here or on origin,
    or when origin cannot be asked; what the release step wrote is then set aside (:func:`_set_aside`)."""
    try:
        _require_base(base)
        _git(["fetch", "origin", base])
        here, there = _git(["rev-parse", "HEAD"]), _git(["rev-parse", f"origin/{base}"])
        if (here, there) != (head, head):
            raise _base_changed(base, f"now at {here} here and {there} on origin; approved {tag} at {head}")
    except ReleaseError as exc:
        raise ReleaseError(exc.error, "\n".join(filter(None, (exc.detail, _set_aside(tag))))) from None


def _tag_here(tag: str, released: str) -> None:
    """Make here the ``tag`` that origin has just taken at ``released``, unsigned like it; warn when it cannot be made,
    never fail: the release is published. A fetch may have brought it already."""
    made = run_git(["tag", "--no-sign", tag, released], check=False)
    if made.returncode == 0:
        return
    if run_git(["rev-parse", "--quiet", "--verify", f"refs/tags/{tag}"], check=False).stdout.strip() != released:
        print(f"warning: {tag} is published, but it could not be made here: {last_line(made)}", file=sys.stderr)


def _push(tag: str, base: str, released: str) -> None:
    """Push ``released`` on ``base`` and under ``tag``, together. By its id: git would read again the names it is given,
    which may have moved. A push that ends on an error may have been taken, its answer lost with the connection: it
    fails only when origin does not say that the tag is there. The tag is made here after it: a refused push leaves
    none."""
    try:
        _git(["push", "--atomic", "origin", f"{released}:refs/heads/{base}", f"{released}:refs/tags/{tag}"])
    except ReleaseError:
        if _remote_sha(f"refs/tags/{tag}") != released:
            raise


def publish(tag: str, version: str, base: str, head: str, step: Path) -> dict:
    """Run the step, check that ``base`` is still at the approved ``head``, commit, push the base and the tag together;
    then check the remote. Returns the ``checks``."""
    run_step(step, version, get_main_worktree())
    check_base(tag, base, head)
    # The tree was clean: everything changed is the step's work.
    _git(["add", "--all"])
    # The commit is skipped when the step changed nothing (the version was already this one).
    message = f"bump version to {version}"
    committed = run_git(["diff", "--cached", "--quiet"], check=False).returncode != 0
    if committed:
        _git(["commit", "-m", message])
    released = _git(["rev-parse", "HEAD"])
    # Someone may have committed, or left the base, in this checkout since the comparison.
    if (_git(["rev-parse", f"{released}^@"]) if committed else released) != head:
        now = f"this checkout is now on {get_current_branch() or 'no branch'}, at {released}"
        left = f'; the release\'s own commit, "{message}", is there, unpublished: remove it before a new release'
        raise _base_changed(base, f"approved {tag} at {head}; {now}{left if committed else ''}")
    _push(tag, base, released)
    _tag_here(tag, released)

    remote_tag = _remote_sha(f"refs/tags/{tag}")
    if remote_tag not in (released, None):
        detail = f"{tag} → {remote_tag}, HEAD {released}"
        raise ReleaseError("the remote tag does not point at the released commit", detail)
    remote_base = _remote_sha(f"refs/heads/{base}")
    moved = REMOTE_UNKNOWN if remote_base is None else f"moved on to {remote_base}"
    return {
        "tag_on_origin": REMOTE_UNKNOWN if remote_tag is None else True,
        "base_on_origin": "same" if remote_base == released else moved,
    }


# --------------------------------------------------------------------------- #
# What became of the publication: --wait
# --------------------------------------------------------------------------- #

# How long GitHub may show no run of the tag, or give no usable answer, before the wait gives up, in seconds.
NO_ANSWER_S = 120
# How long the runs may take: with the last reading, less than the hour that a command may last.
RUNS_S = 50 * 60
# How long one call of gh may take.
GH_LIMIT_S = 30.0

WORKFLOWS = ".github/workflows"


def _commit_of(tag: str) -> str:
    """The commit of ``tag`` on origin, empty when origin has no such tag; the one of the tag here when origin cannot be
    asked, and ``ReadError`` when there is none."""
    ref = f"refs/tags/{tag}"
    try:
        commit = _remote_sha(ref)
    except subprocess.TimeoutExpired:  # it hangs, where gh, which goes another way, may answer
        commit = None
    if commit is None:
        commit = run_git(["rev-parse", "--quiet", "--verify", f"{ref}^{{commit}}"], check=False).stdout.strip()
        if not commit:
            raise pr_ready.ReadError(f"the commit of {tag} is not known")
    return commit


def _that_count(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The runs, the most recent first, less the ones that a newer run of their workflow replaces. A tag that is made
    may start a workflow twice, on its push and on its creation: neither replaces the other."""
    kept: list[dict[str, Any]] = []
    events: dict[Any, set[Any]] = {}
    for one in runs:
        seen, event = events.setdefault(one.get("workflowDatabaseId"), set()), one.get("event")
        if not seen or (event not in seen and seen | {event} == {"push", "create"}):
            seen.add(event)
            kept.append(one)
    return kept


def _ended_on(runs: list[dict[str, Any]]) -> str:
    """What runs that have all ended say together."""
    ends = {run.get("conclusion") for run in runs}
    if not ends <= {"success", "skipped", "neutral"}:
        return "failed"
    return "passed" if "success" in ends else "skipped"


def _watch(tag: str, main_dir: Path) -> tuple[str, list[dict[str, Any]]]:
    """Read the runs of ``tag`` until they have all ended, or until a limit: the value of ``workflow``, ``none`` when
    GitHub showed none, and the runs last seen."""
    start = answered = monotonic()
    runs: list[dict[str, Any]] = []
    commit = ""
    while True:
        try:
            with time_limit(GH_LIMIT_S):
                commit = commit or _commit_of(tag)
                found = pr_ready.read_runs(str(main_dir), "--branch", tag, "--commit", commit) if commit else []
        except pr_ready.ReadError, OSError, subprocess.SubprocessError:
            if monotonic() - answered >= NO_ANSWER_S:
                return "unavailable", runs
        else:
            answered = monotonic()
            runs = _that_count(found) or runs
            if runs and all(run.get("status") == "completed" for run in runs):
                return _ended_on(runs), runs
            if not runs and answered - start >= NO_ANSWER_S:
                return "none", runs
        if monotonic() - start >= RUNS_S:
            return "pending", runs
        sleep(pr_ready.POLL_S)


def _matches(pattern: str, tag: str) -> bool:
    """Whether ``tag`` matches a filter pattern of GitHub: ``*`` (no ``/``), ``**``, ``?`` and ``+`` (of the character
    before), ``[…]``, and ``\\`` before a character taken as it is."""
    parts: list[str] = []
    for token in re.findall(r"\\.|\*\*|\[[^\]]+\]|.", pattern, re.DOTALL):
        if token in ("?", "+"):
            if not parts:
                raise ValueError(f"the pattern {pattern!r} starts with {token}")
            parts[-1] = f"(?:{parts[-1]}){token}"
        elif token in ("*", "**"):
            parts.append("[^/]*" if token == "*" else ".*")
        elif len(token) > 1 and token[0] == "[":
            parts.append("[" + re.sub(r"[\\^\[&~|]", r"\\\g<0>", token[1:-1]) + "]")
        else:
            parts.append(re.escape(token[-1]))
    return re.fullmatch("".join(parts), tag, re.DOTALL) is not None


def _patterns(push: dict[Any, Any], key: str) -> list[str]:
    found = push[key]
    patterns = [found] if isinstance(found, str) else found
    if not isinstance(patterns, list) or not patterns or not all(isinstance(one, str) for one in patterns):
        raise ValueError(f"{key} is not a list of patterns")
    return patterns


def _starts_on(workflow: object, tag: str) -> bool:
    """Whether GitHub starts ``workflow``, a workflow file as YAML gives it, when ``tag`` is pushed; ``ValueError`` for
    a shape that is not known."""
    if not isinstance(workflow, dict):
        raise ValueError("it is not a workflow")
    # YAML reads the key `on` as true.
    on = workflow.get("on", workflow.get(True))
    events = {on: None} if isinstance(on, str) else dict.fromkeys(on) if isinstance(on, list) else on
    if not isinstance(events, dict):
        raise ValueError("what starts it, `on`, is not a word, a list or an object")
    if "create" in events:
        return True
    if "push" not in events:
        return False
    push = {} if events["push"] is None else events["push"]
    if not isinstance(push, dict):
        raise ValueError("`push` is not an object")
    if "tags" in push:
        starts = False
        for pattern in _patterns(push, "tags"):  # in order: the last one that matches decides
            if _matches(pattern.removeprefix("!"), tag):
                starts = not pattern.startswith("!")
        return starts
    if "tags-ignore" in push:
        return not any(_matches(pattern, tag) for pattern in _patterns(push, "tags-ignore"))
    # `paths` does not count: GitHub does not evaluate it for a tag.
    return not {"branches", "branches-ignore"} & push.keys()


def _expected(tag: str, missing: str | None) -> tuple[dict[str, str], list[dict[str, str]]]:
    """The workflow files that start on ``tag``, read in its commit, each with the name that GitHub gives to its runs,
    and what could not be read of them, with the reason. ``missing``: why PyYAML is out of reach. It raises nothing: the
    watch has its answer already."""
    if missing is not None:
        return {}, [{"file": WORKFLOWS, "why": missing}]
    import yaml  # noqa: PLC0415 - for --wait alone, once it is within reach

    ref = f"refs/tags/{tag}"
    expected: dict[str, str] = {}
    unread: list[dict[str, str]] = []
    try:
        listed = _git(["ls-tree", "--full-tree", "--name-only", "-z", ref, f"{WORKFLOWS}/"])
        for path in filter(None, listed.split("\0")):
            if not path.endswith((".yml", ".yaml")):
                continue
            try:
                workflow = yaml.safe_load(_git(["show", f"{ref}:{path}"]))
                if _starts_on(workflow, tag):
                    expected[path] = str(workflow.get("name") or path)
            except Exception as exc:  # noqa: BLE001 - whatever is wrong in one file, the others are read
                unread.append({"file": path, "why": _why(exc)})
    except (ReleaseError, OSError, ValueError) as exc:
        unread.append({"file": WORKFLOWS, "why": _why(exc)})
    return expected, unread


def _why(exc: Exception) -> str:
    """The reason in one line."""
    text = f"{exc.error}: {exc.detail}" if isinstance(exc, ReleaseError) else str(exc)
    return " ".join(text.split()) or type(exc).__name__


def wait(tag: str, main_dir: Path, missing: str | None) -> dict[str, Any]:
    """The answer of ``--wait``. ``missing``: why PyYAML is out of reach, ``None`` when it is not."""
    workflow, runs = _watch(tag, main_dir)
    expected, unread = _expected(tag, missing) if workflow != "unavailable" else ({}, [])
    # A run bears the title that its workflow gives (`run-name:`), or else its name; the name of a workflow is the one it
    # has today, the title may come from the tagged commit.
    names = [{run.get("name"), run.get("workflowName")} - {None, ""} for run in runs]
    return {
        "tag": tag,
        "workflow": "not started" if workflow == "none" and expected else workflow,
        "runs": [
            {
                "name": pr_ready.run_name(run),
                "state": run.get("conclusion") or run.get("status"),
                "url": run.get("url"),
            }
            for run in runs
        ],
        "expected": list(expected),
        # A run with no name may be any of them.
        "without_run": [path for path, name in expected.items() if name not in set().union(*names)]
        if all(names)
        else [],
        "unread": unread,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create release")
    parser.add_argument("--dry-run", action="store_true", help="Show the tag and HEAD to approve")
    parser.add_argument("--tag", help="The approved dry run's tag")
    parser.add_argument("--head", help="The approved dry run's HEAD")
    parser.add_argument("--state", metavar="TAG", help="Read what the release of TAG left; change nothing")
    parser.add_argument("--wait", metavar="TAG", help="Wait for the workflow runs of TAG, then say how they ended")
    args = parser.parse_args()
    if sum(map(bool, (args.state, args.wait, args.dry_run or args.tag or args.head))) > 1:
        output_json({"error": "bad arguments", "detail": "--state and --wait each go alone"})
        return 2
    if args.wait:
        missing = harness_env.reach("yaml")
        output_json(wait(args.wait, get_main_worktree(), missing))
        return 0
    if args.state:
        try:
            base = read_base(get_main_worktree())
        except project_settings.SettingsError as exc:
            return task_names.stop(exc).code
        output_json({"tag": args.state, "state": state(args.state, base)})
        return 0
    if args.dry_run == bool(args.tag and args.head) or (args.dry_run and (args.tag or args.head)):
        output_json({"error": "bad arguments", "detail": "give --dry-run, or the approved --tag and --head"})
        return 2

    try:
        main_dir = get_main_worktree()
        base, step = read_project(main_dir)
        tag, head = prepare(base)
        if not args.dry_run and (tag, head) != (args.tag, args.head):
            raise _base_changed(base, f"now {tag} at {head}; approved {args.tag} at {args.head}")
        version = tag.lstrip("v")
        # The real run does not ask the dry-run brick again: the release step decides.
        said = dry_run_step(version, main_dir) if args.dry_run else None
    except project_settings.SettingsError as exc:
        return task_names.stop(exc).code
    except ReleaseError as exc:
        output_json({"error": exc.error, "detail": exc.detail})
        return 1
    if args.dry_run:
        output_json(
            {"dry_run": True, "tag": tag, "version": version, "head": head}
            | ({"release_step": said} if said is not None else {})
        )
        return 0

    try:
        checks = publish(tag, version, base, head, step)
    except ReleaseError as exc:
        output_json({"error": exc.error, "detail": exc.detail, "tag": tag, "state": state(tag, base)})
        return 1
    output_json({"status": "released", "tag": tag, "version": version, "checks": checks})
    return 0


if __name__ == "__main__":
    sys.exit(main())
