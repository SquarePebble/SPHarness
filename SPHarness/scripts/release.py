#!/usr/bin/env python3
"""Create a release: determine tag, run the project's release step, commit, tag, push.

Usage::

    python SPHarness/scripts/release.py --dry-run
    python SPHarness/scripts/release.py --tag <tag> --head <sha>
    python SPHarness/scripts/release.py --state <tag>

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
(the tree was clean), commits it when there is something, and pushes the base
and the tag together: origin takes both or neither. The tag is then made here
too, or a warning on stderr says why not. After the push it checks
that the remote tag points at the released commit, and reads the remote base
and the release workflow's state. The step's output is captured: stdout stays
one JSON object.

A real run stopped from outside (a time limit) prints nothing: ``--state
<tag>`` then reads, on the base of the settings and changing nothing, what
that release left: ``{"tag", "state"}``, ``state`` as below.

Output: JSON. Dry run: ``{"dry_run": true, "tag", "version", "head", "release_step"?}``.
Real run: ``{"status": "released", "tag", "version", "checks"}``,
``checks`` being ``{"tag_on_origin", "base_on_origin", "workflow"}``.
A refusal or a failure: ``{"error", "detail"}``; once the real run has
started changing things, also ``tag`` and ``state`` (what a partial
release left behind).

Exit codes: 0 = done; 1 = refused or failed; 2 = bad arguments or bad
project settings.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import bricks  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import harness_submodule  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

from utils import get_current_branch, get_main_worktree, last_line, output_json, run, run_gh, run_git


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


def workflow_state(tag: str) -> str:
    """The release workflow's run for ``tag``: ``passed``, ``failed``, ``pending`` or ``unavailable``."""
    try:
        result = run_gh(
            [
                "run",
                "list",
                "--workflow",
                "release.yml",
                "--branch",
                tag,
                "--limit",
                "1",
                "--json",
                "status,conclusion",
            ],
            check=False,
        )
        runs = json.loads(result.stdout) if result.returncode == 0 else None
    except OSError, subprocess.SubprocessError, json.JSONDecodeError:
        runs = None
    if not isinstance(runs, list):
        return "unavailable"
    if not runs or runs[0].get("status") != "completed":
        return "pending"
    return "passed" if runs[0].get("conclusion") == "success" else "failed"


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


def publish(tag: str, version: str, base: str, head: str, step: Path) -> dict:
    """Run the step, check that ``base`` is still at the approved ``head``, commit, push the base and the tag together;
    then check the remote. Returns the ``checks``."""
    run_step(step, version, get_main_worktree())
    check_base(tag, base, head)
    # The tree was clean: everything changed is the step's work.
    _git(["add", "--all"])
    # The commit is skipped when the step changed nothing (the version was already this one).
    if run_git(["diff", "--cached", "--quiet"], check=False).returncode != 0:
        _git(["commit", "-m", f"bump version to {version}"])
    released = _git(["rev-parse", "HEAD"])
    # The tag is made here only once origin took it: a refused push leaves none.
    _git(["push", "--atomic", "origin", base, f"HEAD:refs/tags/{tag}"])
    _tag_here(tag, released)

    remote_tag = _remote_sha(f"refs/tags/{tag}")
    if remote_tag != released:
        detail = f"{tag} → {remote_tag}, HEAD {released}"
        raise ReleaseError("the remote tag does not point at the released commit", detail)
    remote_base = _remote_sha(f"refs/heads/{base}")
    return {
        "tag_on_origin": True,
        "base_on_origin": "same" if remote_base == released else f"moved on to {remote_base}",
        "workflow": workflow_state(tag),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Create release")
    parser.add_argument("--dry-run", action="store_true", help="Show the tag and HEAD to approve")
    parser.add_argument("--tag", help="The approved dry run's tag")
    parser.add_argument("--head", help="The approved dry run's HEAD")
    parser.add_argument("--state", metavar="TAG", help="Read what the release of TAG left; change nothing")
    args = parser.parse_args()
    if args.state:
        if args.dry_run or args.tag or args.head:
            output_json({"error": "bad arguments", "detail": "--state goes alone"})
            return 2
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
