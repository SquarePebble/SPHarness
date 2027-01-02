#!/usr/bin/env python3
"""Start the adoption of the harness, in a project that already lives and that has just added it as a submodule.

The line that a person types, once, in a terminal, at the root of the project::

    git submodule add -b release https://github.com/SquarePebble/SPHarness.git SPHarness && python3 SPHarness/scripts/adopt.py

It leaves the branch ``sph-adoption``, with one commit that holds the harness, what ``sync_project.py`` gives and a
skeleton of each file that the project must write (``skeletons.py``). Nothing of the project is replaced, nothing is
pushed, and ``.claude/settings.json``, which holds the agents' rights, is left out of the commit, to be read first. It
says last what ``check_project.py`` still finds missing, then what becomes of the session that leads the rest,
``/sph-adopt``, started in the background with Remote Control: a run starts it when it asked its question or made the
commit. Any other run, and one whose session Claude Code refuses to start, gives the command to type.

**Before any change**, everything is checked, then the rights are shown and a yes is asked, in the terminal. One thing comes
before: the harness's own Python, downloaded into ``.sph/python``, on which the rest of the script runs
(``harness_env.go_on_own``). Only the place where the line was typed is checked before it. No option
answers in the person's place. A refusal says what to correct and how to go on. It also gives the commands that undo the
line, but only while they can harm nothing: the index holds the harness, the last commit does not, and the branch is not
cut (:func:`_give_up`).

**Then**, in this order: the environment, first, for it needs the network; the branch; the setting of ``.gitmodules``
that keeps the project's fetches to the project; the sync, which also makes the label of the epics; the labels of the
lanes; the skeletons and the lines of the entry files; the commit; the project check; the session. Each step does only what is not
done yet, so that a run that stopped is finished by the next one. Once the last commit holds the harness, the script
commits nothing more: what a person is writing is never committed.

Exit 0: done, also when things are still missing, or when the session did not start. Exit 2: refused, or the answer was no: nothing was
changed but ``.sph/python``; one ``error:`` line on stderr for each cause. Exit 1: a step failed; what was done stays, and the script, run again, goes on
from there.

No permission of the harness names this script, which writes the agents' rights (``SPHarness/docs/install.md``, "Why no
right for these three commands").

macOS's ``python3``, 3.9, starts this file, then an older one reads its refusal. So nothing but ``harness_env``,
``processes`` and ``project_settings`` is imported on a Python too old for the harness, and no syntax here is newer than theirs.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import harness_env  # type: ignore[import-not-found]
import processes  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]

if harness_env.too_old() is None:
    import check_project  # type: ignore[import-not-found]
    import harness_submodule  # type: ignore[import-not-found]
    import skeletons  # type: ignore[import-not-found]
    import sync_project  # type: ignore[import-not-found]
    import targets  # type: ignore[import-not-found]
    from launchers import claude_cli, phase_launch  # type: ignore[import-not-found]

    import utils  # type: ignore[import-not-found]

REPO_ROOT = Path(__file__).resolve().parents[2]
NAME = "SPHarness"
BRANCH = "sph-adoption"
MESSAGE = "Add the harness"
URL = "https://github.com/SquarePebble/SPHarness.git"
COMMAND = "python3 SPHarness/scripts/adopt.py"
ORDER = "/sph-adopt"
MODULES = ".gitmodules"
ORIGINAL = "SPHarness/install/claude-settings.json"
PAGE = "SPHarness/docs/install.md"
PYTHONS = harness_env.PYTHONS.as_posix()
# No answer: the end of the input, or an interruption. Named here, for the formatter writes a list of exceptions as an older
# Python cannot read it.
_NO_ANSWER = (EOFError, KeyboardInterrupt)
# What git is asked without: the environment and the Python of the harness, which the script never counts.
_NOT_MADE = tuple(f":(exclude){path.as_posix()}" for path in harness_env.MADE)
# The paths that a message names, at most.
_NAMED = 10
# When a hook runs, in a person's words.
MOMENTS = {
    "SessionStart": "when a session starts",
    "PreToolUse": "before each command",
    "Stop": "at the end of a turn",
}
# What the broad rights can do, said when the original holds them.
BROAD = (
    (("git push",), "can overwrite or delete a branch of the repository"),
    (("gh api",), "can write to any repository that your gh login can reach"),
    (("git checkout", "git stash", "git rebase", "git branch"), "can lose work that is not pushed"),
)


class Refused(Exception):
    """The adoption does not start: each cause, then how to go on, in lines. ``undoes``: these lines hold the undo of the
    line already."""

    def __init__(self, causes: list[str], go_on: list[str], *, undoes: bool = False) -> None:
        super().__init__("; ".join(causes))
        self.causes = causes
        self.go_on = go_on
        self.undoes = undoes


class StepFailed(Exception):
    """Something could not be done, or read; the message says what, and why."""


# --------------------------------------------------------------------------- #
# What git says, and the way to give up: read on any Python
# --------------------------------------------------------------------------- #


def _git(where: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return processes.run(["git", "-C", str(where), *args], check=False)


def _said(result: subprocess.CompletedProcess[str]) -> str:
    """All that a failed command said."""
    return "\n".join(filter(None, (result.stderr.strip(), result.stdout.strip()))) or f"exit {result.returncode}"


def _top(root: Path) -> Path | None:
    """The top of the repository that holds ``root``; ``None`` when there is none."""
    try:
        return Path(os.path.realpath(project_settings.toplevel_of(root)))
    except subprocess.CalledProcessError:
        return None


def _committed(top: Path, path: str = NAME, commit: str = "HEAD") -> bool:
    """Whether ``commit``, by default the last one, holds ``path``, as a submodule, a directory or a file."""
    result = _git(top, "ls-tree", commit, "--", path)
    return result.returncode == 0 and result.stdout != ""


def _recorded(top: Path, path: str = NAME) -> bool:
    """Whether the index holds ``path`` as a submodule."""
    return _git(top, "ls-files", "-s", "--", path).stdout.startswith("160000 ")


def _branch(root: Path) -> str:
    """The current branch; nothing when ``HEAD`` is on none."""
    return _git(root, "branch", "--show-current").stdout.strip()


def _branch_exists(root: Path) -> bool:
    return _git(root, "show-ref", "--verify", "--quiet", f"refs/heads/{BRANCH}").returncode == 0


def _sections(top: Path, commit: str = "") -> dict[str, str]:
    """The submodules that ``.gitmodules`` declares, or the one of ``commit``: the section of each, by its path."""
    source = ["--blob", f"{commit}:{MODULES}"] if commit else ["-f", str(top / MODULES)]
    listed = _git(top, "config", *source, "--get-regexp", r"^submodule\..*\.path$").stdout
    pairs = (line.partition(" ") for line in listed.splitlines())
    return {path: key[: -len(".path")] for key, _, path in pairs}


def _staged(top: Path, path: str) -> bool:
    """Whether the index holds ``path`` as it is on the disk. Git takes no submodule out of it while ``.gitmodules`` has a
    change that is not staged."""
    return _git(top, "diff", "--quiet", "--", path).returncode == 0


def _undo(top: Path, path: str, root: Path) -> list[str]:
    """The commands that take back all that the line did, to run in ``top``; ``path`` is the harness's there."""
    commands = [] if _staged(top, MODULES) else [shlex.join(["git", "add", "--", MODULES])]
    commands += [
        shlex.join(["git", "submodule", "deinit", "--quiet", "--force", "--", path]),
        shlex.join(["git", "rm", "--quiet", "--force", "--", path]),
    ]
    if (top / path / ".git").exists():
        kept = _git(top / path, "rev-parse", "--absolute-git-dir").stdout.rstrip("\n")
        if kept:
            commands.append(shlex.join(["rm", "-rf", os.path.relpath(os.path.realpath(kept), str(top))]))
    if not _committed(top, MODULES) and set(_sections(top)) <= {path}:
        commands.append(shlex.join(["git", "rm", "--quiet", "--force", "--", MODULES]))
    made = [root / path for path in harness_env.MADE if os.path.lexists(str(root / path))]
    if made:
        commands.append(shlex.join(["rm", "-rf", *(os.path.relpath(str(path), str(top)) for path in made)]))
    return commands


def _give_up(root: Path) -> list[str]:
    """How to give the adoption up, in lines: the commands of the undo while nothing but the line was done, the section
    of the page once the branch is cut, and nothing when the last commit holds the harness: a project that has it is
    never told how to remove it."""
    top = _top(root)
    if top is None:
        return []
    path = os.path.relpath(os.path.join(os.path.realpath(str(root)), NAME), str(top))
    if _committed(top, path) or not _recorded(top, path):
        return []
    if _branch_exists(top):
        return [f'To give the adoption up: {PAGE}, "Give an adoption up".']
    commands = _undo(top, path, root)
    if top != Path(os.path.realpath(str(root))):
        commands.insert(0, shlex.join(["cd", str(top)]))
    return ["To give up, and remove all that the line added:", *(f"  {command}" for command in commands)]


# --------------------------------------------------------------------------- #
# The refusals
# --------------------------------------------------------------------------- #


def _line(top: Path, path: str = NAME) -> str:
    """The line to type again: with the address that this harness was added from, which its clone keeps when the project
    declares it no more."""
    section = _sections(top).get(path, f"submodule.{path}")
    url = _git(top, "config", "-f", str(top / MODULES), "--get", f"{section}.url").stdout.strip()
    if not url and (top / path / ".git").exists():
        url = _git(top / path, "remote", "get-url", "origin").stdout.strip()
    url = url or URL
    return f"{shlex.join(['git', 'submodule', 'add', '-b', 'release', url, NAME])} && {COMMAND}"


def _some(paths: list[str]) -> str:
    more = f" and {len(paths) - _NAMED} more" if len(paths) > _NAMED else ""
    return ", ".join(paths[:_NAMED]) + more


def _another_adoption(root: Path) -> Refused:
    """The branch exists, and it is not the current one: how to go on with it, or to start another one."""
    staged = _recorded(root)
    go_on = []
    if staged and _committed(root, commit=BRANCH):
        # The line was typed again: what it staged would stop git from going back to the branch.
        go_on += ["To go on with it, take back first what the line staged here:"]
        go_on.append(f"  {shlex.join(['git', 'rm', '--quiet', '--cached', '--', NAME])}")
        if not _committed(root, MODULES) and set(_sections(root)) <= {NAME}:
            go_on.append(f"  {shlex.join(['git', 'rm', '--quiet', '--force', '--', MODULES])}")
        else:
            section = _sections(root).get(NAME, f"submodule.{NAME}")
            go_on.append(f"  {shlex.join(['git', 'config', '-f', MODULES, '--remove-section', section])}")
            go_on.append(f"  {shlex.join(['git', 'add', '--', MODULES])}")
        go_on.append(f"  git switch {BRANCH} && {COMMAND}")
    else:
        go_on += ["To go on with it:", f"  git switch {BRANCH} && {COMMAND}"]
    go_on += [
        f'To start another one, delete it, which loses all that was written on it ({PAGE}, "Give an adoption up"), then go on:',
    ]
    # Git shows the harness's directory, which this branch does not know, with a slash at its end.
    left = [path for path in _changed(root, *_own_paths()) if path.rstrip("/") not in (NAME, MODULES)]
    left += [path for path in _hidden_there(root) if path not in left]
    if left:
        # A run leaves the rights out of its commit, and one that stopped before it leaves all that it wrote: git carries
        # them from branch to branch, and the tree is not clean. So are the agents rendered there, no more hidden here.
        go_on.append(f"  git stash push --include-untracked -m 'files of the adoption' -- {shlex.join(left)}")
    go_on.append(f"  git branch -D {BRANCH}")
    go_on.append(f"  {COMMAND if staged else _line(root)}")
    return Refused([f"the branch {BRANCH} exists, and it is not the current one: an adoption was started there"], go_on)


def _hidden_there(root: Path) -> list[str]:
    """The untracked files that git shows on this branch, and that the harness's part of ``.gitignore`` hides on the
    branch of the adoption; the environment and its Python aside (:data:`_NOT_MADE`)."""
    ours = [".", *_NOT_MADE]
    patterns = f"--exclude-from={sync_project.INSTALL / 'gitignore'}"
    listed = _git(root, "ls-files", "-z", "--others", "--ignored", patterns, "--", *ours)
    if listed.returncode != 0:
        raise StepFailed(f"git ls-files failed: {_said(listed)}")
    hidden = set(listed.stdout.split("\0"))
    return [path for path in _changed(root, *ours) if path in hidden]


def _check_typed(root: Path) -> None:
    """The line was typed at the root of a repository, on its main checkout: read on any Python, before the download of the
    harness's own, which would go to another place."""
    top = _top(root)
    if top is None:
        raise Refused([f"no git repository holds {root}"], ["Type the line at the root of the project's repository."])
    here = Path(os.path.realpath(str(root)))
    if top != here:
        line = _line(top, os.path.relpath(str(here / NAME), str(top)))
        raise Refused(
            [f"the harness must be at the root of the repository, {top}, and it was added in {here}"],
            [f"Give this up with the commands below, then type the line in {top}:", f"  {line}"],
        )
    main = project_settings.main_checkout_of(root)
    if main is not None and not project_settings.same_file(main, root):
        raise Refused(
            [f"{here} is a worktree: an adoption starts on the main checkout, {main}"],
            [f"Give this up with the commands below, then type the line in {main}:", f"  {_line(top)}"],
        )


def _check_place(root: Path) -> None:
    """The repository is one in which an adoption can start, or go on."""
    if _git(root, "rev-parse", "--verify", "--quiet", "HEAD").returncode != 0:
        raise Refused(
            ["the repository has no commit, and the branch of the adoption is cut from one"],
            [
                "Undo the line with the commands below, make a first commit, then type the line again:",
                f"  {_line(root)}",
            ],
        )
    adopting = _branch(root) == BRANCH
    if _committed(root) and not adopting:
        raise Refused(
            ["the last commit already holds the harness: there is no adoption to start"],
            [
                "What the project still lacks: SPHarness/sph SPHarness/scripts/check_project.py",
                f'Another version of the harness: {PAGE}, "Update".',
            ],
        )
    if _branch_exists(root) and not adopting:
        raise _another_adoption(root)
    if not _recorded(root):
        raise Refused(
            [f"{NAME}/ is no submodule of this repository, and this script adopts the harness as one"],
            [f'Plain files are put in place by hand: {PAGE}, "Install".'],
        )


def _repository(root: Path) -> tuple[str, str]:
    """The project's repository on GitHub, by its name, and why ``gh`` does not reach it: one of the two is empty."""
    try:
        result = utils.run_gh(
            ["repo", "view", "--json", "nameWithOwner"], check=False, cwd=str(root), stdin=subprocess.DEVNULL
        )
    except OSError as exc:
        return "", f"gh cannot be started ({exc}): install it, then run gh auth login"
    if result.returncode == 0:
        try:
            return str(json.loads(result.stdout)["nameWithOwner"]), ""
        except (ValueError, TypeError, KeyError) as exc:
            return "", f"gh repo view gave an answer that cannot be read ({exc!r})"
    said = next(iter(result.stderr.strip().splitlines()), f"exit {result.returncode}")
    if utils.gh_logged_out(result):
        return "", f"gh is not logged in: run gh auth login ({said})"
    return (
        "",
        f"gh finds no repository of this project on GitHub, and a task is an issue there: create or name it ({said})",
    )


# Shows what a project hides of its submodules, by the setting ``ignore`` of each.
_ALL_INSIDE = "--ignore-submodules=none"


def _changed(root: Path, *paths: str, options: tuple[str, ...] = ()) -> list[str]:
    """What ``git status`` shows of ``paths``, each file by its path."""
    shown = _git(root, "status", "--porcelain", "-z", "--untracked-files=all", "--no-renames", *options, "--", *paths)
    if shown.returncode != 0:
        raise StepFailed(f"git status failed: {_said(shown)}")
    return [entry[3:] for entry in shown.stdout.split("\0") if entry]


def _own_paths() -> list[str]:
    """Every path that the script writes, or has written, in the project."""
    entry_files = [name for name, _ in check_project.ENTRY_FILES]
    written = sync_project.written_paths(sync_project.INSTALL)
    return list(dict.fromkeys([NAME, MODULES, *written, *skeletons.PLACES, *entry_files]))


def _foreign(root: Path) -> list[str]:
    """The changes in the tree that are not the script's own."""
    own = {NAME, MODULES, *(_own_paths() if _branch(root) == BRANCH else [])}
    return [path for path in _changed(root, ".", *_NOT_MADE) if path not in own]


def _in_git(root: Path) -> dict[str, set[str]]:
    """The names that git's index has, of its files and of their directories, by their path in small letters. Nothing
    where no repository is."""
    found: dict[str, set[str]] = {}
    seen = {""}
    for listed in _git(root, "ls-files", "-z").stdout.split("\0"):
        path = listed
        while path not in seen:
            seen.add(path)
            parent, _, name = path.rpartition("/")
            found.setdefault(path.lower(), set()).add(name)
            path = parent
    return found


class OtherName(NamedTuple):
    """The name, with other capitals, of what the script writes: whether git has it, and whether the disk does."""

    name: str
    in_git: bool
    on_disk: bool


def _other_name(root: Path, path: str, in_git: dict[str, set[str]]) -> OtherName | None:
    """The other name of what answers to ``path`` on a disk that ignores the case of letters: git's first, for git
    commits under it whatever the disk shows, then the disk's. The last part alone is compared."""
    place = root / path
    names = os.listdir(place.parent) if os.path.lexists(str(place)) else []
    for name in sorted(in_git.get(path.lower(), set()) - {place.name}):
        # On a disk that tells capitals apart, the two are two files.
        other = place.parent / name
        if names and os.path.lexists(str(other)) and os.path.samestat(os.lstat(str(other)), os.lstat(str(place))):
            return OtherName(name, in_git=True, on_disk=name in names)
    if place.name in names:
        return None
    found = next((name for name in names if name.lower() == place.name.lower()), None)
    return None if found is None else OtherName(found, in_git=False, on_disk=True)


def _other_capitals(root: Path) -> dict[str, OtherName]:
    """The directories in which the script writes and that are there under a name with other capitals, by the path that
    they must have, each before those that it holds: git would not see the files under the name that the script gives
    them, or would not commit them."""
    parents = {parent for path in _own_paths() for parent in Path(path).parents if parent.name}
    in_git = _in_git(root)
    others = ((parent.as_posix(), _other_name(root, parent.as_posix(), in_git)) for parent in sorted(parents))
    return {path: other for path, other in others if other is not None}


def _rename(wanted: str, other: OtherName) -> str:
    """How to give a directory the name that it must have, from that directory on: git moves only what it tracks. Two
    moves, for a disk that ignores capitals takes the two names for one; and git refuses a commit that names them."""
    real = Path(wanted).with_name(other.name).as_posix()
    move = "git mv" if other.in_git else "mv"
    commit = " and commit it, with a plain git commit that names no path, for a stash would take it back"
    return f"{real}{commit if other.in_git else ''}: {move} {real} {real}.new && {move} {real}.new {wanted}"


def _out_of_reach(root: Path) -> dict[str, str]:
    """What stands between the project and the files that the script writes, each with why: git follows no link to a
    directory, and commits nothing of the project inside another submodule. The files that the sync changes in place must
    not be links either: what they lead to would change, and no commit of the harness would hold it."""
    found = {}
    others = set(_sections(root)) - {NAME}
    for path in _own_paths():
        for parent in [*reversed(Path(path).parents)][1:]:
            place = parent.as_posix()
            if (root / parent).is_symlink():
                found[place] = f"it is a link to {os.readlink(root / parent)}: make it a directory of the project"
                break
            if place in others:
                found[place] = "it is a submodule, and the project's own files go there: move it"
                break
    for path in (sync_project.SETTINGS, sync_project.IGNORE):
        if (root / path).is_symlink():
            found[path] = f"it is a link to {os.readlink(root / path)}: make it a file of its own"
    return found


class Ready(NamedTuple):
    """What the checks found: the repository on GitHub, and whether the rights are still to give."""

    repository: str
    rights: bool


class Module(NamedTuple):
    """What ``git status`` says of a submodule that is not as the last commit records it."""

    merging: bool  # its two sides are in conflict
    staged: str  # what changed in the index, ``git status``'s letter, "." for nothing
    there: str  # what changed in the tree since
    moved: bool  # another commit is checked out than the one of the index
    known: bool  # the last commit holds it as a submodule
    recorded: str  # the commit that the last commit holds


def _submodules(where: Path, *options: str) -> dict[str, Module]:
    """The submodules that make the tree ``where`` not clean, by their path: what git holds as one in its index or its
    last commit, whatever ``.gitmodules`` declares."""
    shown = _git(where, "status", "--porcelain=v2", "-z", "--untracked-files=all", "--no-renames", *options)
    if shown.returncode != 0:
        raise StepFailed(f"git status failed: {_said(shown)}")
    found = {}
    for entry in shown.stdout.split("\0"):
        merging = entry.startswith("u ")
        if not merging and not entry.startswith("1 "):
            continue
        # A conflict has two fields more: the mode and the commit of its third side.
        _, changed, inside, mode, _, _, recorded, *_, path = entry.split(" ", 10 if merging else 8)
        if inside.startswith("S"):
            known = mode == harness_submodule.MODE
            found[path] = Module(merging, changed[0], changed[1], inside[1] == "C", known, recorded)
    return found


def _in(holder: str, *args: str) -> str:
    """A command of git, run in the submodule ``holder``, or in the project when it is empty."""
    return shlex.join(["git", *(["-C", holder] if holder else []), *args])


def _shown_command(*steps: str) -> str:
    """A command as it is printed, on a line of its own; each step needs the one before."""
    return f"      {' && '.join(steps)}"


def _repositories(paths: list[str], within: str = "") -> list[str]:
    """What to do with those of ``paths`` that are repositories which git does not hold, a slash at their end, in lines:
    no stash takes them."""
    return [
        f"  {within}{path} is a repository of its own, which git does not hold: move it out of the project, or delete it"
        for path in paths
        if path.endswith("/")
    ]


def _unfinished_merge(path: str) -> list[str]:
    return [f"  {path} is a submodule in a merge that is not finished: finish the merge, or give it up, first"]


def _not_in(root: Path, heads: list[str], start: str = "HEAD") -> list[str]:
    """The commits of ``start``, by default the current branch, that none of the commits ``heads`` holds, each by its short
    hash and its subject; one of ``heads`` that is not known here is passed over."""
    shown = ("--no-show-signature", "--ignore-missing", "--format=%h (%s)")
    result = _git(root, "log", *shown, start, "--not", *heads)
    if result.returncode != 0:
        raise StepFailed(f"git log failed: {_said(result)}")
    return result.stdout.splitlines()


class Unpushed(NamedTuple):
    """Why the adoption does not start on commits that GitHub lacks, nothing when it has them all; how to push them, in
    lines; and whether no push can, for GitHub's branch has commits that this one lacks."""

    why: str = ""
    push: tuple[str, ...] = ()
    diverged: bool = False


def _unpushed(root: Path) -> Unpushed:
    """The commits that GitHub lacks. The branch of the adoption, once pushed, would publish them, and its pull request
    carry them."""
    # Its branches as it has them now, never as the references here remember them: it may have deleted one since. Nothing
    # here changes, for this runs before the question.
    listed = _git(root, "ls-remote", "--heads", "origin")
    if listed.returncode != 0:
        return Unpushed(f"whether GitHub has all the commits of the current branch is not known: {_said(listed)}")
    branches = {ref: head for head, _, ref in (line.partition("\t") for line in listed.stdout.splitlines())}
    heads = sorted(set(branches.values()))
    unknown = [head for head in heads if _git(root, "cat-file", "-e", f"{head}^{{commit}}").returncode != 0]
    if unknown and _not_in(root, heads):
        # Another computer may have pushed them: their commits are fetched, and no reference is written.
        quiet = ("--quiet", "--no-write-fetch-head", "--no-tags", "--no-recurse-submodules")
        fetched = _git(root, "fetch", *quiet, "origin", *unknown)
        if fetched.returncode != 0:
            return Unpushed(f"whether GitHub has all the commits of the current branch is not known: {_said(fetched)}")
    commits = _not_in(root, heads)
    if not commits:
        return Unpushed()
    why = f"GitHub lacks {len(commits)} commit(s) of the current branch: {_some(commits)}"
    branch = _branch(root)
    there = branches.get(f"refs/heads/{branch}")
    theirs = _not_in(root, ["HEAD"], there) if there else []
    if theirs:
        lacked = f"the current branch lacks {len(theirs)} commit(s) of {branch} on GitHub: {_some(theirs)}"
        return Unpushed(f"{why}; and {lacked}", diverged=True)
    push = shlex.join(["git", "push", "-u", "origin", branch or "HEAD:refs/heads/<a name>"])
    return Unpushed(why, ("Push the commits that GitHub lacks, for an adoption starts from what it has:", f"  {push}"))


def _settle_inside(root: Path, holder: str, *, moving: bool) -> list[str]:
    """What to do with the changes inside the submodule ``holder``, in lines: its own files, then the submodules that it
    has, which nothing done in ``holder`` alone reaches. Each goes back to what ``holder`` records. Nothing when it is
    clean, or not there. ``moving``: ``holder`` itself may go to another commit next, which one that is missing, filled
    again, could be in the way of."""
    if not (root / holder / ".git").exists():
        return []
    # What the project hides would still stop an update.
    nested = _submodules(root / holder, _ALL_INSIDE)
    own = [path for path in _changed(root / holder, options=(_ALL_INSIDE,)) if path.rstrip("/") not in nested]
    # A stash puts back the .gitmodules of the last commit.
    sections = _sections(root / holder, "HEAD")
    lines = []
    for name, module in nested.items():
        if not module.known and not module.merging:
            # Before the stash, which takes it out of the index when it was declared.
            lines += [
                f"  {holder}/{name} is a submodule that no commit of {holder} holds yet. To take it out, then move "
                f"{holder}/{name} out of the project, or delete it:",
                _shown_command(_in(holder, "rm", "--quiet", "--cached", "--force", "--", name)),
            ]
    lines += _repositories(own, f"{holder}/")
    if any(not path.endswith("/") for path in own):
        lines += [
            f"  {holder} is a submodule with changes inside it. Stash them there, or clean them:",
            _shown_command(_in(holder, "stash", "push", "--include-untracked")),
        ]
    for name, module in nested.items():
        path = f"{holder}/{name}"
        if module.merging:
            lines += _unfinished_merge(path)
        elif module.known:
            elsewhere = module.moved or module.staged != "."
            lines += _settle_inside(root, path, moving=moving or elsewhere)
            if elsewhere or module.there != "M":
                missing = not (root / path / ".git").exists()
                lines += _put_back(root, holder, name, module, None if moving and missing else sections.get(name))
    return lines


def _held(where: Path, commit: str) -> dict[str, str] | None:
    """The submodules that ``commit`` holds in the repository ``where``: the commit of each, by its path. ``None`` when
    it is not known there."""
    listed = _git(where, "ls-tree", "-r", "-z", commit)
    if listed.returncode != 0:
        return None
    entries = [entry.partition("\t") for entry in listed.stdout.split("\0")]
    return {path: entry.split()[2] for entry, _, path in entries if entry.startswith(f"{harness_submodule.MODE} ")}


def _registered(where: Path, section: str | None) -> bool:
    """Whether an update in ``where`` reaches the submodule of ``section``: it passes over the others."""
    return section is not None and _git(where, "config", "--get", f"{section}.url").returncode == 0


def _checkout(root: Path, path: str, commit: str) -> list[str]:
    """The steps that check out ``commit`` in the repository ``path``, which may not know it yet."""
    known = _git(root / path, "cat-file", "-e", f"{commit}^{{commit}}").returncode == 0
    return [*([] if known else [_in(path, "fetch")]), _in(path, "checkout", commit)]


def _way_back(root: Path, holder: str, name: str, module: Module, section: str | None) -> list[str]:
    """The command that puts the submodule ``name`` of ``holder`` as the last commit there records it, between what is to
    do by hand before it and after it, in lines. ``section``: its own in ``.gitmodules``, ``None`` when it is not declared: git then
    does not know where it comes from."""
    path = f"{holder}/{name}" if holder else name
    clone = (root / path / ".git").exists()
    steps = []
    if module.staged != "." and module.known:
        # An update obeys the index, where what is staged would stay.
        steps.append(_in(holder, "restore", "--staged", "--", name))
    if "T" in (module.staged, module.there):
        steps.append(shlex.join(["rm", "-rf", path]))
    if section is not None:
        # An update passes over one that the configuration does not know, and may be set to another way than a checkout.
        if not _registered(root / holder, section):
            steps.append(_in(holder, "submodule", "init", "--", name))
        steps.append(_in(holder, "submodule", "update", "--checkout", "--recursive", "--", name))
    elif clone:
        steps += _checkout(root, path, module.recorded)
        steps.append(_in(path, "submodule", "update", "--checkout", "--recursive"))
    else:
        # To git, an empty directory is a submodule that was not asked for.
        steps.append(shlex.join(["mkdir", "-p", path]))
    now, then = _nested_clones(root, path), _held(root / path, module.recorded) if clone else {}
    sections = _sections(root / path, module.recorded) if clone else {}
    # Emptied, not removed: git takes a submodule whose directory is missing for a change, and refuses a checkout.
    first, last = [], []
    for nested, commit in now.items():
        inside = f"{path}/{nested}"
        if then is None:
            brought = _registered(root / path, _sections(root / path).get(nested))
            other = "or delete it" if brought else "for no command brings it back"
            first += [
                f"  First empty {inside}, and keep its directory: move what it holds out of the project, {other}.",
                f"  The recorded commit of {path} is not known there, and may hold something else in that place"
                + ("; else the command fills it again." if brought else "."),
            ]
        elif nested in then:
            if then[nested] != commit and not _registered(root / path, sections.get(nested)):
                steps += _checkout(root, inside, then[nested])
        elif _in_the_way(root / path, module.recorded, nested):
            first += [
                f"  First empty {inside}, and keep its directory: move what it holds out of the project, or delete it.",
                f"  The recorded commit of {path} holds something else in that place, which git does not write over it.",
            ]
        else:
            last += [
                f"  The recorded commit of {path} does not hold {inside}: git leaves it there. Once back,",
                f"  move {inside} out of the project, or delete it.",
            ]
    return [*first, _shown_command(*steps), *last]


def _in_the_way(where: Path, commit: str, path: str) -> bool:
    """Whether ``commit`` holds files at ``path``, or a file in the place of one of the directories that lead to it."""
    if _git(where, "cat-file", "-e", f"{commit}:{path}").returncode == 0:
        return True
    parents = [parent.as_posix() for parent in Path(path).parents if parent.name]
    return any(_git(where, "cat-file", "-t", f"{commit}:{parent}").stdout.strip() == "blob" for parent in parents)


def _nested_clones(root: Path, path: str) -> dict[str, str]:
    """The submodules that the commit checked out in ``path`` holds, and that are there: the commit of each."""
    if not (root / path / ".git").exists():
        return {}
    held = _held(root / path, "HEAD") or {}
    return {nested: commit for nested, commit in held.items() if (root / path / nested / ".git").exists()}


def _put_back(root: Path, holder: str, name: str, module: Module, section: str | None) -> list[str]:
    """How to put the submodule ``name`` of ``holder`` back, in lines (:func:`_way_back`)."""
    path = f"{holder}/{name}" if holder else name
    clone = (root / path / ".git").exists()
    what = "it" if section is not None or clone else "its directory"
    if "T" in (module.staged, module.there):
        said = f"{path} is a submodule, and something else is in its place. To delete that, and put {what} back"
    elif "D" in (module.staged, module.there):
        said = f"{path} is a submodule that was removed. To put {what} back"
    else:
        said = f"{path} is a submodule at another commit than the one that {holder} records. To go back to that one"
    left = f", which leaves behind a commit made inside {path}" if clone else ""
    return [f"  {said}{left}:", *_way_back(root, holder, name, module, section)]


def _settle(root: Path, path: str, module: Module, *, alone: bool) -> list[str]:
    """What to do with the submodule ``path`` of the project, which makes the tree not clean, in lines: the changes
    inside it first, then its commit. ``alone``: ``.gitmodules`` stays out of the commit, for it holds the harness
    too."""
    if module.merging:
        return _unfinished_merge(path)
    sections = _sections(root)
    section, clone = sections.get(path), (root / path / ".git").exists()
    # With no other submodule than the harness, and unknown to the last commit, the undo of the line removes it.
    modules = not alone and (_committed(root, MODULES) or bool(set(sections) - {NAME}))
    paths = [path, MODULES] if modules else [path]
    gone, replaced = "D" in (module.staged, module.there), "T" in (module.staged, module.there) and module.known
    if module.staged == "D" and not (section and clone) or module.there == "D" and module.known and not section:
        said = [f"  {path} is a submodule whose removal is not committed. To commit it:"]
        if os.path.lexists(str(root / path)):
            # A commit that names the path would take a clone back, and fails on another directory, an empty one included.
            said = [
                f"  {path} is a submodule whose removal is not committed, and something is still in its place.",
                f"  Move {path} out of the project, stash what it holds or delete it, then commit the removal:",
            ]
        return [*said, _shown_command(_in("", "commit", "-m", f"Remove {path}", "--", *paths))]
    if gone and not section:
        # The undo, printed on the project's branch, may remove .gitmodules.
        stage = [_in("", "add", "--", MODULES)] if (alone or modules) and not _staged(root, MODULES) else []
        return [
            f"  {path} is a submodule that was added, then removed. To forget it:",
            _shown_command(*stage, _in("", "rm", "--cached", "--", path)),
        ]
    if replaced and not section:
        return [
            f"  {path} is a submodule, and something else is in its place. To commit that:",
            _shown_command(_in("", "commit", "-m", f"Replace {path}", "--", *paths)),
        ]
    lines = _settle_inside(root, path, moving=module.moved or module.staged != ".")
    if gone or replaced:
        lines += _put_back(root, "", path, module, section)
    if not module.known:
        lines += [
            f"  {path} is a submodule that no commit of the project holds yet. To commit it:",
            _shown_command(_in("", "commit", "-m", f"Add {path}", "--", *paths)),
        ]
    elif (module.moved or module.staged != ".") and not gone and not replaced:
        back = _way_back(root, "", path, module, section)
        # Not 1 either when the recorded commit is not known there: made elsewhere, it is newer than the last update.
        if _git(root / path, "merge-base", "--is-ancestor", "HEAD", module.recorded).returncode != 1:
            lines += [
                f"  {path} is a submodule behind the commit that the project records, a newer one. To go to that one, which",
                f"  leaves behind a commit made inside {path}:",
                *back,
            ]
        else:
            lines += [
                f"  {path} is a submodule at another commit than the one that the project records. To record that commit in",
                "  its place:",
                _shown_command(_in("", "commit", "-m", f"Move {path}", "--", path)),
                f"  or to go back to the recorded one, which leaves behind a commit made inside {path}:",
                *back,
            ]
    return lines


def _once_together(root: Path, correction: str, renames: list[str], foreign: list[str], within: list[str]) -> list[str]:
    """How to go on from a branch that has diverged, in lines, in the order in which they are followed. No command brings
    the two sides together: a merge or a rebase is the project's choice, and each is refused, or loses something, in some
    projects."""
    changes = ["Then commit your changes, or stash them" + (":" if within else "."), *within]
    return [
        "Undo first what the line added, for it is in the way of the rest. It is also how to give up:",
        _shown_command(*_undo(root, NAME, root)),
        *(
            ["Then commit the correction. Name the new path too, when you move a file:", correction]
            if correction
            else []
        ),
        *(f"Then rename {rename}" for rename in renames),
        *(changes if foreign else []),
        f"Then bring the two sides together the way the project does, until GitHub has the commits of {_branch(root)}.",
        "Then type the line again:",
        f"  {_line(root)}",
    ]


def _check(root: Path) -> Ready:
    """Everything else that can stop the adoption, before any change; raises :class:`Refused`."""
    _check_place(root)
    adopting, committed = _branch(root) == BRANCH, _committed(root)
    causes: list[str] = []
    go_on = [f"Then run: {COMMAND}"]
    repository, unreachable = _repository(root)
    if unreachable:
        causes.append(unreachable)
    claude = claude_cli.readiness()
    if claude.why:
        causes.append(f"the claude command is {claude.why}: {claude.to_do}")
    found = sync_project.plan(root, sync_project.INSTALL)
    causes += map(str, found.problems)
    unreached = _out_of_reach(root)
    causes += [f"{path}: {why}" for path, why in unreached.items()]
    corrected = sorted({*(problem.path for problem in found.problems), *unreached})
    correction = ""
    if corrected and not committed:
        shown = shlex.join(corrected)
        correction = f"  git add --all -- {shown} && git commit -m 'Make room for the harness' -- {shown}"
        go_on = [
            "Commit the correction alone, for a plain commit would take the harness too, then push it. Name the new path",
            "too, when you move a file:",
            correction,
            *go_on,
        ]
    rights = any(change.path == sync_project.SETTINGS for change in found.changes)
    if rights and not sys.stdin.isatty():
        causes.append(
            "the agents' rights need a yes typed in a terminal, and the input is not one: run this in a terminal"
        )
    capitals = _other_capitals(root)
    causes += [
        f"{Path(wanted).with_name(other.name).as_posix()}: its name must be {wanted}, where the harness writes"
        + ("" if other.on_disk else ": the disk has that name, and git the other one")
        for wanted, other in capitals.items()
    ]
    foreign = _foreign(root)
    submodules = _submodules(root) if foreign else {}
    # A submodule that is there, and whose removal is staged, shows twice: the second time with a slash.
    foreign = [path for path in foreign if not (path.endswith("/") and path[:-1] in submodules)]
    if foreign:
        causes.append(f"the tree is not clean: {_some(foreign)}")
    # What is committed on the branch of the adoption, once it is cut, is part of it.
    unpushed = Unpushed() if adopting else _unpushed(root)
    if unpushed.why:
        causes.append(unpushed.why)
    renames = [_rename(wanted, other) for wanted, other in capitals.items()]
    # Git keeps no change of what is inside another submodule: it is put aside there.
    within = _repositories(foreign)
    for path in foreign:
        if path in submodules:
            within += _settle(root, path, submodules[path], alone=adopting and not committed)
    if unpushed.diverged:
        raise Refused(causes, _once_together(root, correction, renames, foreign, within), undoes=True)
    if foreign or capitals:
        if adopting and (committed or not capitals):
            ours = [path for path in foreign if path not in submodules and not path.endswith("/")]
            alone = "" if committed else ", and nothing else, for the harness is not committed yet"
            go_on = [
                *([f"Commit or stash these changes{alone}, for example:"] if foreign else []),
                *([f"  git stash push --include-untracked -- {shlex.join(ours)}"] if ours else []),
                *within,
                *(f"Rename {rename}" for rename in renames),
                f"Then run: {COMMAND}",
            ]
        else:
            undo = f'Give this adoption up first: {PAGE}, "Give an adoption up".'
            if not adopting:
                undo = "Undo the line first, with the commands below: a commit or a stash made before would take the harness too."
            go_on = [
                undo,
                *(f"Then rename {rename}" for rename in renames),
                "Then commit and push your changes, or stash them, and type the line again:",
                *within,
                f"  {_line(root)}",
            ]
    if causes:
        raise Refused(causes, [*unpushed.push, *go_on])
    return Ready(repository, rights)


# --------------------------------------------------------------------------- #
# The question
# --------------------------------------------------------------------------- #


def _shown(rule: str) -> str:
    """A right as a person reads it: the command that it allows, whatever follows it."""
    if not (rule.startswith("Bash(") and rule.endswith(")")):
        return rule
    command = rule[len("Bash(") : -1]
    return command[: -len(":*")] if command.endswith(":*") else command


def question(root: Path, repository: str) -> str:
    """What the yes gives and what it starts."""
    original = sync_project.settings_original(sync_project.INSTALL)
    rules = original["permissions"]["allow"]
    others = list(dict.fromkeys(_shown(rule) for rule in rules if not sync_project.script_in(rule)))
    scripts = sum(sync_project.script_in(rule) is not None for rule in rules)
    hooks = [(event, hook) for event, groups in original["hooks"].items() for each in groups for hook in each["hooks"]]
    moments = list(dict.fromkeys(MOMENTS.get(event, event) for event, _ in hooks))
    run = list(dict.fromkeys(sync_project.script_in(hook["command"]) or hook["command"] for _, hook in hooks))
    broad = [
        f"  - {', '.join(there)}: {what}"
        for commands, what in BROAD
        if (there := [command for command in commands if command in others])
    ]
    by_program: dict[str, list[str]] = {}
    for command in others:
        by_program.setdefault(command.split()[0], []).append(command)
    starts = [f"  - the branch {BRANCH}" if _branch(root) != BRANCH else f"  - the rest of the branch {BRANCH}"]
    if not _committed(root):
        starts.append("  - one local commit on it, and nothing pushed")
    starts += [
        f"  - the labels of the tasks, visible to all, in {repository} on GitHub",
        f'  - a session of Claude Code, "{_session_name(root)}", which leads you through the rest, from your phone too',
        "Stay until the last line: when Claude Code refuses to start that session, as in a folder that it was never told",
        "to trust, one command remains to paste here.",
    ]
    return "\n".join(
        [
            "",
            "The harness gives Claude Code rights in this repository, so that a task runs without a prompt.",
            "They hold for every Claude Code session in it and, once committed, for everyone who works in it.",
            "",
            f"What runs without asking: {scripts} rules for the harness's own scripts, and",
            *(f"  - {', '.join(commands)}" for commands in by_program.values()),
            "",
            "Among them, the broad ones:",
            *broad,
            "",
            *(["Claude Code's auto-memory is turned off here."] if original["autoMemoryEnabled"] is False else []),
            f"{len(hooks)} hooks run {', '.join(run)}: {', '.join(moments)}.",
            f"All of it is in {ORIGINAL}.",
            "",
            "A yes starts:",
            *starts,
            "",
        ]
    )


def _agreed(root: Path, repository: str) -> bool:
    """The person's answer: only ``y`` or ``yes`` is a yes."""
    print(question(root, repository))
    try:
        answer = input("Give these rights and start the adoption? [y/N] ")
    except _NO_ANSWER:
        print()
        return False
    return answer.strip().lower() in ("y", "yes")


# --------------------------------------------------------------------------- #
# The steps after the yes
# --------------------------------------------------------------------------- #


def _done(result: subprocess.CompletedProcess[str], what: str) -> None:
    if result.returncode != 0:
        raise StepFailed(f"{what}: {_said(result)}")


def _build(root: Path) -> None:
    problem = harness_env.build(root)
    if problem is not None:
        raise StepFailed(f"the harness's environment could not be built: {problem}")


def _cut(root: Path) -> str:
    """Be on the branch; what to say of it, with the commit that it was cut from."""
    before = _branch(root)
    if before != BRANCH:
        _done(_git(root, "switch", "--quiet", "-c", BRANCH), f"the branch {BRANCH} could not be cut")
        return f"branch: {BRANCH}, cut from {before or 'no branch'} at {_short(root, 'HEAD')}"
    if not _committed(root):
        return f"branch: {BRANCH}, cut at {_short(root, 'HEAD')}"
    # The commit that added the harness, the last one when it was added twice.
    added = _git(root, "log", "--no-show-signature", "-1", "--format=%H", "--diff-filter=A", "--", NAME).stdout.strip()
    return f"branch: {BRANCH}, cut at {_short(root, f'{added}^')}"


def _short(root: Path, commit: str) -> str:
    """A commit as a person reads it: its short hash and its subject."""
    return _git(root, "log", "--no-show-signature", "-1", "--format=%h (%s)", commit).stdout.strip()


def _keep_fetches(root: Path) -> None:
    if harness_submodule.fetches_alone(root) is None:
        return
    key = harness_submodule.fetch_key(root)
    _done(_git(root, "config", "-f", str(root / MODULES), key, "false"), f"{MODULES} could not be written")
    print(f"updated: {MODULES}")


def _sync() -> None:
    if sync_project.main([]) != 0:
        raise StepFailed("sync_project.py stopped, for the cause above")


def _labels(root: Path) -> None:
    """One that cannot be made stops nothing: the project check then gives its command."""
    for name, (color, description) in targets.LANE_LABELS.items():
        sync_project.give_label(root, name, color, description)


def _write(root: Path, path: str, text: str, done: str) -> None:
    target = root / path
    try:
        # A file that is there keeps its mode.
        mode = utils.private_mode(target) if target.exists() else None
        utils.atomic_write(target, text, mode=mode)
    except (OSError, ValueError) as exc:
        raise StepFailed(f"{path} could not be written: {exc}") from None
    print(f"{done}: {path}")


def _skeletons(root: Path) -> None:
    """Each one where nothing is; a link that leads nowhere is there."""
    for place in skeletons.PLACES:
        if not os.path.lexists(str(root / place)):
            _write(root, place, skeletons.original(place), "written")


def _entry_file(root: Path, name: str, wanted: str) -> None:
    """The file ``name`` holds its line: it is made with it, or receives it."""
    path = root / name
    try:
        text = path.read_bytes().decode("utf-8") if path.exists() else ""
    except (OSError, ValueError) as exc:
        print(f"left: {name} — it cannot be read ({exc}): add the line {wanted} to it")
        return
    if check_project.holds_line(text, wanted):
        return
    new = sync_project.added_at_end(text, [wanted])
    if check_project.holds_line(new, wanted):
        _write(root, name, new, "updated" if path.exists() else "written")
    else:
        print(f"left: {name} — it ends inside a block of code that is not closed: close it, and add the line {wanted}")


def _renamed_alone(name: str, other: OtherName) -> str:
    """The command that gives an entry file its name: by git when it has the file under the other one."""
    if other.in_git:
        return f"git mv {other.name} {name} && git commit -m 'Rename {other.name}'"
    return f"mv {other.name} {name}"


def _entry_files(root: Path) -> None:
    """A link is left, and named: the page that it leads to is another tool's, or would import itself. So are two files
    with one text: the project keeps them identical, and a line added to each would break the check that ties them."""
    agents, claude = (name for name, _ in check_project.ENTRY_FILES)
    linked = {name: os.readlink(root / name) for name in (agents, claude) if (root / name).is_symlink()}
    in_git = _in_git(root)
    tied = check_project.same_text(root)
    for name, wanted in check_project.ENTRY_FILES:
        other = _other_name(root, name, in_git)
        if tied:
            twin = claude if name == agents else agents
            rename = "" if other is None else f". Its name must be {name}, first: {_renamed_alone(name, other)}"
            print(f"left: {name} — it has the same text as {twin}: {ORDER} makes them one text, in {agents}{rename}")
        elif other is not None and other.in_git:
            rename = _renamed_alone(name, other)
            print(
                f"left: {name} — git has it under the name {other.name}. After this run, type: {rename}, then run "
                f"{COMMAND} again, which adds the line {wanted}, then commit it"
            )
        elif other is not None:
            print(f"left: {name} — it is there under the name {other.name}: rename it, and add the line {wanted}")
        elif name in linked:
            why = f"it is a link to {linked[name]}: make it a file of its own, with the line {wanted}"
            print(f"left: {name} — {why}")
        elif agents in linked:
            print(f"left: {name} — {agents} is a link: once that is a file of its own, add the line {wanted}")
        else:
            _entry_file(root, name, wanted)


def _ignored(root: Path) -> dict[str, str]:
    """What the script wrote and git ignores, with the pattern of each."""
    try:
        return check_project.ignored(root, [path for path in _own_paths() if path not in (NAME, MODULES)])
    except check_project.GitSilent as exc:
        raise StepFailed(f"what git ignores is not known: {exc}") from None


def _commit(root: Path) -> bool:
    """The one commit: every path of the script that git shows changed, but the rights. Made while the last commit has
    no harness, and never again; whether this run made it."""
    if _committed(root):
        return False
    paths = [path for path in _changed(root, *_own_paths()) if path != sync_project.SETTINGS]
    add = ["add", "--", *paths]
    commit = ["commit", "-m", MESSAGE, "--", *paths]
    for command in (add, commit):
        result = _git(root, *command)
        if result.returncode != 0:
            by_hand = "\n".join(f"  {shlex.join(['git', *each])}" for each in (add, commit))
            raise StepFailed(
                f"the commit was refused: {_said(result)}\n"
                f"Correct the cause, then commit by hand, with the message that the project wants:\n{by_hand}"
            )
    print(f"committed: {_short(root, 'HEAD')}, not pushed")
    return True


def _say_uncommitted(root: Path) -> None:
    hidden = _ignored(root)
    for path, by in hidden.items():
        print(f"not committed: {path} — git ignores it, by {by}")
    rights = sync_project.SETTINGS
    if rights in hidden or _changed(root, rights):
        print(f"not committed: {rights} — it holds the agents' rights: read it first, then commit it")


def _project_check(root: Path) -> None:
    """What is still missing, by the script itself, on the harness's interpreter: the last thing that a run says. Python
    exits 1 on a crash too, as the check does when something is missing: only the last line, ``<n> missing``, tells them
    apart. What the check says on stderr, the traceback of a crash, goes straight to the terminal."""
    print("\nWhat the project check says:", flush=True)
    script = root / NAME / "scripts" / "check_project.py"
    checked = subprocess.run(
        harness_env.command(root, str(script)),
        cwd=str(root),
        stdout=subprocess.PIPE,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    print(checked.stdout, end="")
    code = checked.returncode
    ended = code == 0 or (code == 1 and re.search(r"^\d+ missing\n\Z", checked.stdout, re.MULTILINE))
    if not ended:
        raise StepFailed(
            f"the project check crashed (exit {code}): what the project still lacks is not known. If it crashes each "
            f"time, {ORDER}, typed in a Claude Code session on the project, goes on from there"
        )


def _session_name(root: Path) -> str:
    return f"{root.name} adoption"


def _session(root: Path, start: bool) -> None:
    """The session that leads the rest: started, or, without ``start``, said. The command to type opens it in this
    terminal, where Claude Code can ask whether the folder is trusted: it starts nothing in the background there. It
    gives the name twice: Claude Code lists a session by the first one, and a later run looks for it there."""
    name = _session_name(root)
    manual = phase_launch.manual_command(str(root), ["claude", "-n", name, "--remote-control", name, ORDER])
    said = phase_launch.start_session(root, name, ORDER, manual=manual, here=True, only_look=not start)
    print(f"\n{said['message']}")
    print(f"The adoption goes on with {ORDER}, in a session here")


def _adopt(root: Path, asked: bool) -> None:
    _build(root)
    said = _cut(root)
    _keep_fetches(root)
    _sync()
    _labels(root)
    _skeletons(root)
    _entry_files(root)
    committed = _commit(root)
    print(said)
    _say_uncommitted(root)
    _project_check(root)
    _session(root, start=asked or committed)


# --------------------------------------------------------------------------- #
# The run
# --------------------------------------------------------------------------- #


def _tell(lines: list[str]) -> None:
    sys.stdout.flush()
    for line in lines:
        print(line, file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="adopt.py",
        description="Start the adoption of the harness, just added to this project as a submodule. It downloads the "
        "harness's own Python into .sph/python, then asks before it changes anything else.",
    )
    parser.parse_args(argv)
    root = REPO_ROOT
    try:
        old = harness_env.older_than_all()
        if old is not None:
            raise Refused([old], ["Then run: <a newer python> SPHarness/scripts/adopt.py"])
        _check_typed(root)
        problem = harness_env.go_on_own()
        if problem is not None:
            raise Refused([problem], [f"Then run: {COMMAND}"])
        ready = _check(root)
        if ready.rights and not _agreed(root, ready.repository):
            raise Refused(
                [f"the rights were not given: nothing was changed, but for the harness's own Python, in {PYTHONS}"],
                [f"To start after all: {COMMAND}"],
            )
    except Refused as refused:
        _tell(
            [
                *(f"error: {cause}" for cause in refused.causes),
                *refused.go_on,
                *([] if refused.undoes else _give_up(root)),
            ]
        )
        return 2
    except StepFailed as failed:
        _tell([f"error: {failed}", f"Then run: {COMMAND}", *_give_up(root)])
        return 2
    try:
        _adopt(root, ready.rights)
    except (StepFailed, KeyboardInterrupt) as failed:
        why = str(failed) or "it was interrupted"
        _tell([f"error: {why}", f"What was done stays. To go on from there: {COMMAND}", *_give_up(root)])
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
