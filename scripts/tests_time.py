#!/usr/bin/env python3
"""Say how long the harness's tests take, for a pull request of this repository, and write it there in one comment.

Usage::

    SPHarness/sph scripts/tests_time.py --pr <N>

It runs nothing and waits for nothing: it reads the times of the runs that
happened anyway. On GitHub, that of the step which runs the harness's tests, in
the green runs of their workflow; on this machine, those that ``verify.py
--commit`` keeps in the main checkout (``SPHarness/docs/quality-gate.md``, "What a
run says"). The text gives, for each place, the last time of the task, that of the
last task merged, and a reference. It says that the tests have
grown heavy when the median of the task's time and of those of the last
tasks merged is well above the reference: one slow run is no proof.

On this machine, only the runs that were alone are compared, with those of the same
place, Docker or the machine.

The text is printed, and kept in one comment of the pull request, found again by
its first line. When the session asks "Finish the task?" it puts it in its question
(``docs/project/rules.md``, "Pull requests"), which a script may read back: no line
starts with a number and a point, nor with a label of a led question.

Exit code: 0 whatever could be read or written, the text says what could not; 2
for bad arguments.

This repository's tool, never published with the harness. Standard library
only, with the harness's scripts of this tree.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from statistics import median
from typing import Any

TREE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TREE / "SPHarness" / "scripts"))

import pr_comment  # type: ignore[import-not-found]  # noqa: E402
import pr_ready  # type: ignore[import-not-found]  # noqa: E402
import tests_place  # type: ignore[import-not-found]  # noqa: E402
import verify  # type: ignore[import-not-found]  # noqa: E402

import utils  # type: ignore[import-not-found]  # noqa: E402

GITHUB = "GitHub"
# What the tests should take, in seconds, by place: changed by hand, by a task that makes them lighter. A place that is
# not here has no reference.
REFERENCE: dict[str, float] = {GITHUB: 163, tests_place.DOCKER: 40}
# The tests are said to have grown heavy when the median of this number of times, the task's and those of the last tasks
# merged, reaches the reference times this.
COMPARED = 5
HEAVY = 1.25

WORKFLOW = "sph-harness.yml"
STEP = "Run the harness tests"
FIRST_LINE = "Time of the harness's tests"
PAGE = "SPHarness/docs/harness-tests.md"
SECTION = "a-light-test"
PLACES = {tests_place.DOCKER: "This machine, in Docker", tests_place.MACHINE: "This machine, without Docker"}
MERGED_READ = "100"
NO_TIME = "no time yet for this task"


class Failed(Exception):
    """What could not be read or written, and why."""


@dataclass
class Place:
    """The times of one place. ``said`` is what the text says of the task's last one; ``own`` the one that is compared,
    if any; ``before`` those of the tasks merged, the last merged first, each with its pull request. What was not read
    stays as it is here: ``before`` is then ``None``."""

    name: str
    said: str = "the time of this task could not be read"
    own: float | None = None
    before: list[tuple[int, float]] | None = None
    reference: float | None = None

    def line(self) -> str:
        before = "the time before could not be read" if self.before is None else "none before"
        if self.before:
            before = f"before, {duration(self.before[0][1])} (#{self.before[0][0]})"
        reference = "no reference" if self.reference is None else f"reference, {duration(self.reference)}"
        return f"- {self.name}: {self.said}; {before}; {reference}."

    def heavy(self) -> str | None:
        """The sentence that says that the tests have grown heavy here; ``None`` when nothing shows it."""
        times = [seconds for _, seconds in (self.before or [])[: COMPARED - 1]]
        if self.own is None or self.reference is None or len(times) < COMPARED - 1:
            return None
        middle = median([self.own, *times])
        if middle < self.reference * HEAVY:
            return None
        return (
            f"The tests have grown heavy ({self.name}): the median of the last {COMPARED} tasks is {duration(middle)}, "
            f"{middle / self.reference - 1:.0%} above the reference. You can ask for a clean-up."
        )


def duration(seconds: float) -> str:
    minutes, left = divmod(round(seconds), 60)
    return f"{minutes} min {left:02} s" if minutes else f"{left} s"


# --------------------------------------------------------------------------- #
# What is read
# --------------------------------------------------------------------------- #


def gh(*args: str, stdin: str | None = None) -> str:
    """The stdout of ``gh <args>``; :class:`Failed` when it fails."""
    what = f"gh {args[0]} {args[1]}"
    try:
        result = utils.run_gh(list(args), check=False, cwd=str(TREE), input=stdin)
    except OSError as exc:
        raise Failed(f"{what} could not run ({exc})") from None
    if result.returncode != 0:
        raise Failed(f"{what} failed ({utils.last_line(result)})")
    return str(result.stdout)


def merged_branches(number: int) -> dict[str, int]:
    """The branches of the pull requests merged, but for the one of ``number``, the last merged first, each with its
    pull request."""
    fields = "number,headRefName,mergedAt"
    found = json.loads(gh("pr", "list", "--state", "merged", "--limit", MERGED_READ, "--json", fields))
    branches: dict[str, int] = {}
    for pr in sorted(found, key=lambda pr: str(pr["mergedAt"]), reverse=True):
        if pr["number"] != number:
            branches.setdefault(pr["headRefName"], pr["number"])
    return branches


def step_time(run: dict[str, Any]) -> float | None:
    """What the step of the harness's tests took in ``run``, in seconds; ``None`` when it has no such step."""
    jobs = json.loads(gh("run", "view", str(run["databaseId"]), "--json", "jobs"))["jobs"]
    for step in (step for job in jobs for step in job.get("steps", [])):
        if step["name"] == STEP and step["conclusion"] == "success":
            took = datetime.fromisoformat(step["completedAt"]) - datetime.fromisoformat(step["startedAt"])
            return took.total_seconds()
    return None


def green_runs(*selection: str) -> list[dict[str, Any]]:
    """The green runs of the workflow, the most recent first."""
    try:
        runs = pr_ready.read_runs(str(TREE), "--workflow", WORKFLOW, "--status", "success", *selection)
    except (pr_ready.ReadError, OSError) as exc:
        raise Failed(str(exc)) from None
    return list(runs)


def own_on_github(place: Place, branch: str, head: str) -> None:
    """Fill ``place`` with the time of GitHub for the task's ``branch``."""
    runs = green_runs("--branch", branch)
    place.own = step_time(runs[0]) if runs else None
    place.said = NO_TIME
    if place.own is not None:
        place.said = duration(place.own) + ("" if runs[0]["headSha"] == head else ", not that of the last push")


def before_on_github(place: Place, merged: dict[str, int]) -> None:
    """Fill ``place`` with the times of GitHub for the branches ``merged``: those read before one that fails count."""
    last: dict[str, dict[str, Any]] = {}
    for run in green_runs():
        last.setdefault(run["headBranch"], run)
    found: list[tuple[int, float]] = []
    for name in (name for name in merged if name in last):
        if len(found) == COMPARED - 1:
            break
        if (seconds := step_time(last[name])) is not None:
            found.append((merged[name], seconds))
            place.before = found
    place.before = found


def kept_times() -> list[dict[str, Any]]:
    """The times that ``verify.py`` kept on this machine, the oldest first; a line that is not whole is left out."""
    main = tests_place.main_checkout(TREE)
    if main is None:
        return []
    try:
        lines = (main / verify.TIMES).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    except (OSError, UnicodeDecodeError) as exc:
        raise Failed(f"the times of this machine ({exc})") from None
    times = []
    for line in lines:
        try:
            time = json.loads(line)
            read = {"at": datetime.fromisoformat(time["at"]), "seconds": float(time["seconds"])}
            times.append({**read, **{name: time[name] for name in ("branch", "where", "alone")}})
        except ValueError, TypeError, KeyError:
            continue
    return times


def on_this_machine(place: Place, times: list[dict[str, Any]], branch: str, merged: dict[str, int] | None) -> None:
    """Fill ``place`` with ``times``, those of its kind of place; ``branch`` is empty, and ``merged`` is ``None``, when
    GitHub did not give them."""
    alone = {time["branch"]: time["seconds"] for time in times if time["alone"]}  # the last one of each
    if merged is not None:
        place.before = [(number, alone[name]) for name, number in merged.items() if name in alone]
    if not branch:
        return
    place.own = alone.get(branch)
    own = [time for time in times if time["branch"] == branch]
    if not own:
        place.said = NO_TIME
        return
    place.said = f"{duration(own[-1]['seconds'])}, {own[-1]['at'].astimezone():%d %B at %H:%M}"
    if not own[-1]["alone"]:
        place.said += ", beside another run" + (
            "; none of its runs was alone" if place.own is None else f"; its last run alone, {duration(place.own)}"
        )


# --------------------------------------------------------------------------- #
# The text
# --------------------------------------------------------------------------- #


def text_of(number: int) -> str:
    """The text for the pull request ``number``. What could not be read is said in it."""
    problems: list[str] = []

    def read[Read](what: Callable[[], Read]) -> Read | None:
        try:
            return what()
        except Failed as exc:
            problems.append(str(exc))
        except (ValueError, TypeError, KeyError) as exc:
            problems.append(f"an answer that is not the one expected ({exc!r})")
        return None

    fields = "headRefName,headRefOid,url"
    pr = read(lambda: json.loads(gh("pr", "view", str(number), "--json", fields))) or {}
    branch, head, url = (str(pr.get(name) or "") for name in fields.split(","))
    merged = read(lambda: merged_branches(number))
    github = Place(GITHUB, reference=REFERENCE.get(GITHUB))
    if branch:
        read(lambda: own_on_github(github, branch, head))
    if merged is not None:
        read(lambda: before_on_github(github, merged))
    kept = read(kept_times)
    times = kept or []
    # The place of the task's last run; without one, that of the last run of all.
    where = next((time["where"] for time in reversed(times) if time["branch"] == branch), None)
    where = where or (times[-1]["where"] if times else tests_place.DOCKER)
    here = Place(PLACES.get(where, f"This machine, {where}"), reference=REFERENCE.get(where))
    if kept is not None:
        on_this_machine(here, [time for time in times if time["where"] == where], branch, merged)

    page = f"{url.partition('/pull/')[0]}/blob/main/{PAGE}#{SECTION}" if url else PAGE
    said = [
        "A time alone proves nothing: with the same tests, it grows by half and more when the machine is loaded.",
        *(heavy for place in (github, here) if (heavy := place.heavy())),
        *([f"Could not be read: {'; '.join(problems)}."] if problems else []),
        f"How a test stays light: {page}",
    ]
    return "\n".join([FIRST_LINE, "", github.line(), here.line(), "", "\n\n".join(said)])


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="tests_time.py",
        description="Say how long the harness's tests take, and keep it in one comment of the pull request.",
    )
    parser.add_argument("--pr", type=int, required=True, metavar="N", help="The number of the pull request.")
    number = str(parser.parse_args(argv).pr)
    text = text_of(int(number))
    try:
        pr_comment.keep_one(gh, text, lambda body: body.splitlines()[:1] == [FIRST_LINE], number)
    except (Failed, ValueError, TypeError, KeyError) as exc:
        text += f"\n\nThis text could not be written on the pull request: {exc}."
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
