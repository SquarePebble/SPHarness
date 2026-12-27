"""A task's base branch: the setting, the issue's ``base:<branch>`` label, the protected branches.

Every task starts from a base branch and its PR goes back to it. The
project's default is the setting ``base_branch`` of the tracked
``.sph/settings.json`` (:func:`project_settings.base_branch`); a task set up
with ``--base <branch>`` has another. The setup writes the base of every
task as the label ``base:<branch>`` of its issue, which every phase reads
(:func:`of_task`); an issue with no such label has the setting's base.

A base name passes :func:`project_settings.base_problem` and is not one of
the project's task branches (:func:`problem`): a task's finish deletes its
own branch, which must never be a base.

:func:`setting` raises ``project_settings.SettingsError`` and never exits;
only a script's ``main`` calls :func:`require_setting`, which stops the
script with exit 2 (the guard ``test_only_a_main_stops`` keeps it so).

The git and ``gh`` calls go through ``utils.run_git`` / ``utils.run_gh``.
"""

from __future__ import annotations

import shlex
import subprocess
from collections.abc import Sequence
from pathlib import Path

import project_settings  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

LABEL_PREFIX = "base:"
LABEL_COLOR = "0E8A16"
LABEL_DESCRIPTION = "The task's base branch"


class TaskBaseError(Exception):
    """An issue's ``base:`` labels give no usable base; the message names the labels."""


def label(base: str) -> str:
    """The label that records ``base`` as a task's base: ``base:<base>``."""
    return f"{LABEL_PREFIX}{base}"


def problem(value: object, names: task_names.TaskNames) -> str | None:
    """``None`` when ``value`` may be a task's base, else one line saying what is wrong."""
    found = project_settings.base_problem(value)
    if found is None and isinstance(value, str):
        found = _task_branch_problem(value, names)
    return found


def _task_branch_problem(value: str, names: task_names.TaskNames) -> str | None:
    """No base is a task's branch: a task's finish deletes its own branch, which must never be a base."""
    if names.issue_from_branch(value) is not None:
        return f"{value} is shaped like a task branch of this project"
    return None


def setting(main: str | Path | None, names: task_names.TaskNames) -> str:
    """The project's default base: the setting of the main checkout ``main``.

    :data:`project_settings.DEFAULT_BASE_BRANCH` when ``main`` is ``None``
    (no repository). Raises ``project_settings.SettingsError`` as
    :func:`project_settings.base_branch` does, and, naming the tracked
    file, for a value shaped like one of the project's task branches.
    """
    if main is None:
        return project_settings.DEFAULT_BASE_BRANCH
    return project_settings.base_branch(main, lambda value: _task_branch_problem(value, names))


def require_setting(main: str | Path | None, names: task_names.TaskNames) -> str:
    """:func:`setting`; on a ``SettingsError``, print the stop and exit 2. Only a script's ``main`` calls it.

    The stop is ``{"error": "bad project settings", "detail": <message>}``
    on stdout and ``error: bad project settings: <message>`` on stderr, as
    ``task_names.require_names`` prints them.
    """
    try:
        return setting(main, names)
    except project_settings.SettingsError as exc:
        raise task_names.stop(exc) from None


def is_base_label(name: str) -> bool:
    """``name`` is a ``base:`` label, its prefix in any case: GitHub label names ignore case."""
    return name[: len(LABEL_PREFIX)].lower() == LABEL_PREFIX


def from_labels(labels: list[str], names: task_names.TaskNames) -> str | None:
    """The base of the issue's one ``base:`` label; ``None`` when it has none.

    Raises :class:`TaskBaseError` naming the labels when there are two or
    more, or naming the label when its prefix is not written ``base:`` or its
    base has a :func:`problem`.
    """
    found = [name for name in labels if is_base_label(name)]
    if not found:
        return None
    if len(found) > 1:
        raise TaskBaseError(f"the issue has {len(found)} base labels ({', '.join(found)}): it may have one only")
    if not found[0].startswith(LABEL_PREFIX):
        raise TaskBaseError(f"the label {found[0]} must be written {LABEL_PREFIX}{found[0][len(LABEL_PREFIX) :]}")
    base = found[0].removeprefix(LABEL_PREFIX)
    reason = problem(base, names)
    if reason is not None:
        raise TaskBaseError(f"the label {found[0]} names no usable base: {reason}")
    return base


def of_task(labels: list[str] | None, setting: str, names: task_names.TaskNames) -> str:
    """The task's base: its issue's ``base:`` label, else ``setting`` (``labels`` ``None``: not read)."""
    if labels is None:
        return setting
    return from_labels(labels, names) or setting


def of_issue(issue: int, setting: str, names: task_names.TaskNames) -> tuple[str, list[str]]:
    """The base of the task ``issue`` as GitHub has it now (:func:`of_task`), and the labels of the issue.

    Raises ``utils.IssueReadError`` when the issue cannot be read, :class:`TaskBaseError` when its labels give no base.
    """
    labels = utils.read_issue(issue)["labels"]
    return of_task(labels, setting, names), labels


def ensure_label(base: str) -> str | None:
    """Make sure the repository has the label ``base:<base>``; ``None``, or the error text (:func:`utils.make_label`)."""
    return utils.make_label(label(base), LABEL_COLOR, LABEL_DESCRIPTION)[1]


def unchanged(labels: list[str], base: str) -> bool:
    """``base:<base>`` is already the one ``base:`` label of ``labels``."""
    return [name for name in labels if is_base_label(name)] == [label(base)]


def edited(labels: list[str], base: str) -> list[str]:
    """``labels`` once :func:`set_label` has run: every ``base:`` label replaced by ``base:<base>``."""
    return [name for name in labels if not is_base_label(name)] + [label(base)]


def _edit(issue: int, base: str, labels: list[str]) -> list[str]:
    """The arguments of ``gh`` that make ``base:<base>`` the one ``base:`` label of ``issue``, whose labels are
    ``labels``."""
    wanted = label(base)
    others = [name for name in labels if is_base_label(name) and name != wanted]
    return [
        "issue",
        "edit",
        str(issue),
        "--add-label",
        wanted,
        *(w for name in others for w in ("--remove-label", name)),
    ]


def edit_command(issue: int, base: str, labels: list[str]) -> str:
    """:func:`_edit`, as the command to run by hand."""
    return shlex.join(["gh", *_edit(issue, base, labels)])


def make_command(base: str) -> str:
    """The command that makes the label ``base:<base>`` in the repository, to run by hand."""
    return shlex.join(["gh", "label", "create", label(base), "--color", LABEL_COLOR])


def set_label(where: str | Path | None, issue: int, base: str, labels: list[str]) -> str | None:
    """Make ``base:<base>`` the one ``base:`` label of ``issue``, whose labels are ``labels``; ``None``, or the error.

    Nothing runs when the label is already the only ``base:`` one
    (:func:`unchanged`). Else the label is made in the repository
    (:func:`ensure_label`), then one ``gh issue edit``, run in ``where``,
    adds it and removes the other ``base:`` labels. A ``base:`` label that
    holds a comma, which ``gh`` would split, is refused before any change.
    An error names the command to run by hand.
    """
    if unchanged(labels, base):
        return None
    wanted = label(base)
    comma = next((name for name in labels if is_base_label(name) and "," in name), None)
    if comma is not None:
        return (
            f"the label {comma} of issue #{issue} holds a comma, which gh cannot remove: remove it from the issue "
            "on GitHub, then run again"
        )
    by_hand = edit_command(issue, base, labels)
    error = ensure_label(base)
    if error is not None:
        return f"the label {wanted} could not be made ({error}): run {make_command(base)}, then {by_hand}"
    result = utils.run_gh(_edit(issue, base, labels), check=False, cwd=None if where is None else str(where))
    if result.returncode != 0:
        return f"issue #{issue} could not be labelled {wanted} ({utils.last_line(result)}): run {by_hand}"
    return None


def _git(where: str | Path, args: list[str]) -> subprocess.CompletedProcess[str]:
    """``git -C <where> <args>``."""
    return utils.run_git(["-C", str(where), *args], check=False)


def remote_heads(where: str | Path, branches: Sequence[str] = ()) -> dict[str, str] | str:
    """Those of ``branches`` that exist on ``origin``, every branch there when none is given, each with its commit, in
    one ``git ls-remote``; or git's error text."""
    result = _git(where, ["ls-remote", "--heads", "origin", *(f"refs/heads/{branch}" for branch in branches)])
    if result.returncode != 0:
        return f"git ls-remote origin failed: {utils.last_line(result)}"
    listed = (line.split("\t", 1) for line in result.stdout.splitlines() if "\t" in line)
    heads = {ref.strip().removeprefix("refs/heads/"): commit for commit, ref in listed}
    # git takes each name given for the end of a ref: another branch may end with it.
    return {branch: commit for branch, commit in heads.items() if not branches or branch in branches}


def delete_remote_branch(where: str | Path, branch: str, commit: str | None, *, hooks: bool = True) -> bool | str:
    """Delete ``branch`` on ``origin`` at ``commit``, the one it was read at, and at no other; ``None``: it was not
    there. ``True``; ``False`` when it is not there, as when GitHub removed it by itself; or git's error text."""
    heads = remote_heads(where, [branch])
    if isinstance(heads, str):
        return heads
    if branch not in heads:
        return False
    options = [] if hooks else ["-c", "core.hooksPath=/dev/null"]
    lease = f"--force-with-lease=refs/heads/{branch}:{commit or ''}"
    result = _git(where, [*options, "push", "origin", "--delete", branch, lease])
    if result.returncode != 0:
        return f"it may have received commits since it was read: {utils.last_line(result)}"
    return True


def local_branch(where: str | Path, branch: str) -> bool | str:
    """Whether ``branch`` exists in the repository of ``where``, no network: ``True``, ``False``, or git's error."""
    local = _git(where, ["show-ref", "--verify", "--quiet", f"refs/heads/{branch}"])
    if local.returncode in (0, 1):
        return local.returncode == 0
    return f"git show-ref failed: {utils.last_line(local)}"


def protected(setting: str, pr_base: str | None = None) -> frozenset[str]:
    """The branches never taken for a task branch nor deleted: ``main``, ``master``, ``setting``, ``pr_base``."""
    found = {*project_settings.ALWAYS_PROTECTED, setting}
    if pr_base:
        found.add(pr_base)
    return frozenset(found)
