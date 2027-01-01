#!/usr/bin/env python3
"""The record of a plan's review, or of a diagnosis's: its one writer, which says what to do next.

Usage, from the task's worktree (every command prints one JSON object):
    SPHarness/sph SPHarness/scripts/plan_review.py next --issue <N>
    SPHarness/sph SPHarness/scripts/plan_review.py round --issue <N> --reviewers <agent>[,<agent>…]
    SPHarness/sph SPHarness/scripts/plan_review.py check --issue <N>
    SPHarness/sph SPHarness/scripts/plan_review.py record --issue <N> [--without <agent>[,<agent>…]] < findings.json
    SPHarness/sph SPHarness/scripts/plan_review.py set --issue <N> --id R<n>-<k> --state <state> --note <text>
    SPHarness/sph SPHarness/scripts/plan_review.py note --issue <N> --title <title> < text
    SPHarness/sph SPHarness/scripts/plan_review.py note --issue <N> --alignment|--review-skipped [--title <title>] < text
    SPHarness/sph SPHarness/scripts/plan_review.py keep --issue <N>

The planner judges: it sorts the findings, corrects the story, and says whether a change of the story matters. This
script does the rest, and keeps nothing but the record that people read, ``docs/stories/<prefix>-<N>.plan-review.md``.

- ``next`` changes nothing in the record;
- ``round`` opens a round and writes the prompt of each reviewer; from round 2 on it adds the delta auditor. When the
  plan changes the page of the principles, the reviewer that answers for them gets the project's open issues. A round
  that nobody recorded is opened again under its number, and a check that nobody recorded gives way to the round;
- ``check`` opens a check, the delta auditor alone; refused when none is due;
- ``record`` records the findings of what is open, a JSON list on the standard input, each
  ``{"reviewer", "category", "finding", "state", "note"}``. Refused while a reviewer has no report, unless
  ``--without`` names it;
- ``set`` changes the state of a finding; ``note`` adds a section, its text on the standard input; ``keep`` takes in a
  change of the story that needs no review.

``record``, ``set``, ``note`` and ``keep`` take in the story as it stands. While a round or a check is open, the last
three are refused, but for ``note --review-skipped``, whose section takes the place of the open one.

**The answer** of ``next``: ``action``, ``reason``, ``state`` (the planner's status line, after its mode) and

- ``draft`` — there is no story yet;
- ``record`` — a round or a check is open: ``run``, the command for the reviewers with no report, or ``null``, and
  ``reports``, the files of the others;
- ``round`` — nothing was reviewed; or the story changed and the text it had is gone;
- ``judge-change`` — the story changed since it was last taken in: ``diff_file``;
- ``ask`` — a ``critical`` or ``discuss`` finding is open: ``findings``;
- ``check`` — a check is due: ``why``;
- ``align`` — the alignment check was not made since the last round or skipped review;
- ``finalize`` — nothing is left: ``left_open``, the findings that are still open.

The first one that applies wins. The other commands give it in ``next``; ``round`` and ``check`` give ``run`` too.
``message`` is there when the user must be told that something was left out.

**The record.** A section is a round, a check, the alignment check, a skipped review, or anything else, by the beginning
of its heading. ``story_read:`` is the hash of the story that the reviewers of a round or a check read, ``story_hash:``
that of the story once the section's corrections were in it: a section with the first and not the second is open, and
the last ``story_hash:`` of the record is the story as last taken in. The texts are in git's own store
(``git hash-object -w``), so that a new session, or a worktree built again, compares the same ones; git may drop one
after two weeks, unless it was committed. A record written by hand is read too: a round or a check with no
``story_read:`` is recorded, and the text that it read is unknown.

**A check is due** when the last round accepted a ``critical`` or ``redesign`` finding that no check verified, or when
the text of a contract section (:data:`CONTRACTS`) changed since the last round read it, since the last check was
settled, or since the review was skipped. When the text to compare with is gone or unknown, the check is left out, and
``message`` says it.

Exit codes: 0; 1 on a refusal or a failed call to git or GitHub, ``{"error", "hint"}``, the record unchanged; 2 on bad
project settings, or on a record that cannot be read, whose line ``detail`` names.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, NoReturn

import change_set  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import issue_links  # type: ignore[import-not-found]
import models  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from review_loop import store  # type: ignore[import-not-found]

import utils  # type: ignore[import-not-found]

DELTA = "sph-plan-delta-auditor"
# The reviewers that compare the story with the issue: their prompt holds its body.
READ_THE_ISSUE = frozenset({"sph-plan-scope-guardian", "sph-diag-fix-minimalist"})
# The reviewer that answers for the principles in a plan: the first of them that its round has. A diagnosis changes no
# principle.
READ_THE_PRINCIPLES = ("sph-plan-dev-proxy", "sph-plan-concrete-planner")
# The section of a story that says what goes against a principle that the plan changes.
IMPACT_LIST = "Impact list"
# The characters of the open issues' bodies in a prompt: of one body, and of all of them together.
ISSUE_BODY, ISSUE_BODIES = 1_000, 100_000
CATEGORIES = ("critical", "redesign", "improve", "clarify", "discuss")
STATES = ("resolved", "resolved (note)", "rejected", "open", "left open")
NEED_A_NOTE = ("rejected", "left open")
SERIOUS = ("critical", "redesign")
# What a story binds itself to: the first is a plan's, the others a diagnosis's. A story is compared on those it has.
CONTRACTS = ("Contracts", "Root cause", "Fix plan", "Acceptance")
FINDING_KEYS = ("reviewer", "category", "finding", "state", "note")

ROUND, CHECK, ALIGNMENT, SKIPPED, OTHER = "round", "check", "alignment", "skipped", "other"
_KINDS = (
    (ROUND, re.compile(r"Round (\d+)\b")),
    (CHECK, re.compile(r"Check after round (\d+)\b")),
    (ALIGNMENT, re.compile(r"Alignment check\b")),
    (SKIPPED, re.compile(r"Review skipped\b")),
)
_HASH = re.compile(r"story_hash: *([0-9a-f]{40,64})\s*")
_READ = re.compile(r"story_read: *([0-9a-f]{40,64})\s*")
_ID = re.compile(r"R\d+-\d+")
_TABLE = "| ID | Reviewer | Category | Finding | State |\n|---|---|---|---|---|"
_SCRIPT = "SPHarness/sph SPHarness/scripts/plan_review.py"


class _Refused(Exception):
    """An exit 1: ``answer`` is printed, the record is unchanged."""

    def __init__(self, error: str, hint: str, **more: Any) -> None:
        super().__init__(error)
        self.answer = {"error": error, **more, "hint": hint}


class _Unreadable(Exception):
    """A record that cannot be read: an exit 2."""


# --------------------------------------------------------------------------- #
# Markdown
# --------------------------------------------------------------------------- #


def _lines_outside_code(lines: list[str]) -> list[tuple[int, str]]:
    """The lines that no fenced code block holds, each with its index."""
    fenced = issue_links.fenced_lines(lines)
    return [(index, line) for index, (line, inside) in enumerate(zip(lines, fenced, strict=True)) if not inside]


def _contracts(story: str) -> dict[str, str]:
    """The text of each contract section of ``story``, by its heading."""
    found: dict[str, str] = {}
    for section in issue_links.sections(story):
        if section["title"] in CONTRACTS:
            found[section["title"]] = found.get(section["title"], "") + section["text"]
    return found


def reader_of_the_principles(reviewers: Sequence[str]) -> str | None:
    """The one of ``reviewers`` that answers for the principles in a plan."""
    return next((agent for agent in READ_THE_PRINCIPLES if agent in reviewers), None)


def _changes_the_principles(story: str) -> bool:
    """Whether the plan changes the page of the principles: its contracts name it, or it has an impact list."""
    return targets.PRINCIPLES in _contracts(story).get(CONTRACTS[0], "") or any(
        section["title"] == IMPACT_LIST for section in issue_links.sections(story)
    )


def _cell(text: str) -> str:
    """``text`` as the cell of a table, its line breaks as spaces."""
    escaped: str = utils.table_cell(" ".join(text.splitlines()).strip())
    return escaped


def _cells(line: str) -> list[str]:
    """The cells of a table's row as they are written, escapes included."""
    cells = re.findall(r"((?:\\.|[^\\|]|\\$)*)(?:\||$)", line.strip().removeprefix("|"))
    return cells[:-1]  # the empty match at the end of the line


def _read_cell(cell: str) -> str:
    return re.sub(r"\\([\\|])", r"\1", cell.strip())


def _fenced(text: str, language: str = "") -> str:
    """``text`` in a code block that nothing in it closes."""
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}{language}\n{text.rstrip()}\n{fence}"


# --------------------------------------------------------------------------- #
# The record
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Finding:
    """A row of the record; a ``category`` or a ``state`` that is none of the script's is ``""``."""

    id: str
    reviewer: str
    category: str
    finding: str
    state: str
    note: str
    line: int  # its index in its section

    @property
    def number(self) -> int:
        return int(self.id.partition("-")[2])

    @property
    def serious_and_resolved(self) -> bool:
        return self.category in SERIOUS and self.state == "resolved"

    def shown(self) -> dict[str, str]:
        return {"id": self.id, **{key: getattr(self, key) for key in FINDING_KEYS}}


def _beginning(text: str, known: tuple[str, ...]) -> str:
    """The longest of ``known`` with which ``text`` begins, or ``""``; ``resolved (note: …)`` is ``resolved (note)``."""
    found = (each for each in known if re.match(rf"{re.escape(each.rstrip(')'))}(?!\w)", text))
    return max(found, key=len, default="")


@dataclass(eq=False)
class _Section:
    """A section of the record: its lines as they are, heading included, and what they say."""

    lines: list[str]
    first: int = 1  # the number of its first line in the file
    kind: str = OTHER
    round: int = 0
    read: str | None = None
    hashes: list[tuple[int, str]] = field(default_factory=list)  # each with its line
    reviewers: list[str] = field(default_factory=list)
    verifies: list[str] | None = None
    silent: list[str] = field(default_factory=list)  # the reviewers that gave no report
    findings: list[_Finding] = field(default_factory=list)

    @classmethod
    def of(cls, lines: list[str], first: int, path: str) -> _Section:
        section = cls(lines, first)
        title = lines[0].removeprefix("## ").strip()
        for kind, pattern in _KINDS:
            found = pattern.match(title)
            if found:
                section.kind = kind
                section.round = int(found[1]) if pattern.groups else 0
        for index, line in _lines_outside_code(lines):
            section._take(index, line, path)
        return section

    def _take(self, index: int, line: str, path: str) -> None:
        if found := _HASH.fullmatch(line):
            self.hashes.append((index, found[1]))
        if self.kind not in (ROUND, CHECK):
            return
        if found := _READ.fullmatch(line):
            self.read = found[1]
        elif line.startswith("Reviewers: "):
            self.reviewers = _names(line.removeprefix("Reviewers: "))
        elif line.startswith("Verifies: "):
            self.verifies = _ID.findall(line)
        elif line.startswith("No report from: "):
            self.silent = _names(line.removeprefix("No report from: "))
        elif line.startswith("|"):
            cells = _cells(line)
            name = _read_cell(cells[0]) if cells else ""
            if not _ID.fullmatch(name):
                return
            if len(cells) != 5:
                raise _Unreadable(f"{path}:{self.first + index}: the row of {name} has {len(cells)} cells, not 5")
            _, reviewer, category, text, state = map(_read_cell, cells)
            self.findings.append(
                _Finding(
                    name,
                    reviewer,
                    _beginning(category, CATEGORIES),
                    text,
                    _beginning(state, STATES),
                    state.partition(" — ")[2],
                    index,
                )
            )

    @property
    def open(self) -> bool:
        return self.read is not None and not self.hashes

    @property
    def unaudited(self) -> bool:
        """Its delta auditor gave no report: what it was to verify goes to the next one that runs."""
        return DELTA in self.silent

    @property
    def settled(self) -> str | None:
        """The story once the section was recorded and its own findings answered."""
        return self.hashes[0][1] if self.hashes else None

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    def end_with(self, line: str) -> None:
        while self.lines and not self.lines[-1].strip():
            self.lines.pop()
        self.lines += ["", line, ""]


def _names(text: str) -> list[str]:
    return [name for name in (each.strip() for each in text.split(",")) if name]


class _Record:
    """The record of ``path``: what it holds, and what is written back, a section that did not change word for word."""

    def __init__(self, path: Path, shown: str, title: str) -> None:
        self._path = path
        self._shown = shown  # its path, as an error names it
        try:
            text = path.read_text(encoding="utf-8")
        except FileNotFoundError:
            text = f"# {title}\n"
        except (OSError, UnicodeDecodeError) as exc:
            raise _Unreadable(f"{shown}: {exc}") from None
        self._parse(text)

    def _parse(self, text: str) -> None:
        lines = text.split("\n")
        starts = [index for index, line in _lines_outside_code(lines) if line.startswith("## ")]
        ends = [*starts, len(lines)][1:]
        self._opening = lines[: starts[0]] if starts else lines
        self.sections = [
            _Section.of(lines[start:end], start + 1, self._shown) for start, end in zip(starts, ends, strict=True)
        ]

    @property
    def text(self) -> str:
        return "\n".join(["\n".join(self._opening), *(section.text for section in self.sections)])

    # -- what it holds -------------------------------------------------------

    @property
    def open(self) -> _Section | None:
        return next((section for section in reversed(self.sections) if section.open), None)

    @property
    def recorded(self) -> list[_Section]:
        return [section for section in self.sections if not section.open]

    @property
    def findings(self) -> list[_Finding]:
        return [finding for section in self.sections for finding in section.findings]

    @property
    def taken(self) -> str | None:
        """The story as last taken in."""
        return next((section.hashes[-1][1] for section in reversed(self.sections) if section.hashes), None)

    def last(self, *kinds: str) -> _Section | None:
        """The last recorded section of ``kinds``."""
        return next((section for section in reversed(self.recorded) if section.kind in kinds), None)

    def checks_of(self, round_: _Section) -> list[_Section]:
        return [each for each in self.recorded if each.kind == CHECK and each.round == round_.round]

    def unread(self) -> list[_Section]:
        """The last round, and those before it whose corrections went to an auditor that gave no report."""
        rounds = [section for section in self.recorded if section.kind == ROUND]
        first = len(rounds) - 1
        while first > 0 and rounds[first].unaudited:
            first -= 1
        return rounds[max(first, 0) :]

    def to_verify(self) -> list[_Finding]:
        """The findings of the :meth:`unread` rounds and of their checks, marked ``resolved``, that no check verified;
        with no round, those of the checks after round 0. A check written by hand, which names none, verified those of
        its round."""
        rounds = self.unread()
        numbers = {round_.round for round_ in rounds} or {0}
        checks = [section for section in self.recorded if section.kind == CHECK and section.round in numbers]
        verified: set[str] = set()
        for check in checks:
            if not check.unaudited:
                own = [each.id for round_ in rounds if round_.round == check.round for each in round_.findings]
                verified.update(own if check.verifies is None else check.verifies)
        found = [finding for section in self.recorded if section in (*rounds, *checks) for finding in section.findings]
        return [finding for finding in found if finding.state == "resolved" and finding.id not in verified]

    def start_of_a_check(self) -> str | None:
        """The text from which the diff of the next check starts: the last one from which nothing is left unread."""
        for section in reversed(self.recorded):
            if section.kind == ROUND:
                return self.unread()[0].read
            if section.kind == CHECK and not section.unaudited:
                return section.read
        skipped = self.last(SKIPPED)
        return skipped.settled if skipped is not None else None

    # -- what changes --------------------------------------------------------

    def add(self, heading: str, *blocks: str) -> None:
        """A section at the end, its blocks apart by an empty line."""
        last = self.sections[-1].lines if self.sections else self._opening
        while last and not last[-1].strip():
            last.pop()
        last.append("")
        body = "\n\n".join([f"## {heading}", *blocks])
        self.sections.append(_Section([*body.split("\n"), ""]))

    def drop_the_open_one(self) -> None:
        self.sections = [section for section in self.sections if not section.open]

    def take_in(self, story: str) -> None:
        """Write ``story`` at the end of the record, when it is not the one last taken in."""
        if self.taken != story:
            self.sections[-1].end_with(f"story_hash: {story}")

    def save(self) -> None:
        text = self.text.rstrip("\n") + "\n"
        try:
            utils.atomic_write(self._path, text)
        except (OSError, ValueError) as exc:
            raise _Refused(
                "the record could not be written", "fix the cause, then run this again", detail=str(exc)
            ) from None
        self._parse(text)


# --------------------------------------------------------------------------- #
# The review
# --------------------------------------------------------------------------- #


@dataclass(frozen=True)
class _Due:
    """What a check would be for: ``why`` it is due, ``None`` when it is not; ``left_out``, what the user is told when it
    cannot be made; ``start``, the text from which its diff starts."""

    why: str | None = None
    left_out: str | None = None
    start: str = ""


class _Review:
    """The commands, on the task ``issue`` of the worktree ``root``."""

    def __init__(self, root: Path, issue: int, names: Any) -> None:
        self._root = root
        self._issue = issue
        self._story = names.story_path(issue)
        self._path = names.plan_review_path(issue)
        self._work = names.review_dir(issue)
        self._record = _Record(root / self._path, self._path, f"{names.ref(issue)} — plan review")
        self._texts: dict[str, str | None] = {}

    # -- the story and its texts ---------------------------------------------

    def _git(self, *args: str) -> subprocess.CompletedProcess[str]:
        found: subprocess.CompletedProcess[str] = change_set.run(["git", *args], cwd=str(self._root))
        return found

    def _now(self) -> str:
        """The hash of the story as it stands, its text kept in git's store."""
        if not (self._root / self._story).is_file():
            raise _Refused(f"there is no story: {self._story}", "write the story first")
        kept = self._git("hash-object", "-w", "--", self._story)
        if kept.returncode != 0:
            raise _Refused(
                "git could not keep the text of the story",
                "fix the cause, then run this again",
                detail=kept.stderr.strip(),
            )
        return kept.stdout.strip()

    def _text(self, story: str | None) -> str | None:
        """The text of the story whose hash is ``story``; ``None`` when it is gone, or was never known."""
        if story is None:
            return None
        if story not in self._texts:
            found = self._git("cat-file", "blob", story)
            self._texts[story] = found.stdout if found.returncode == 0 else None
        return self._texts[story]

    def _diff(self, old: str, new: str) -> str:
        """The unified diff between two texts of the story."""
        found = self._git("diff", "--no-color", "--no-ext-diff", "--no-textconv", old, new)
        if found.returncode != 0:
            raise _Refused(
                "git could not compare two texts of the story",
                "fix the cause, then run this again",
                detail=found.stderr.strip(),
            )
        return found.stdout

    def _changed_contracts(self, old: str | None, new: str) -> list[str] | None:
        """The contract sections that differ between two texts; ``None`` when the old one is gone or unknown."""
        if old == new:
            return []
        before, after = self._text(old), self._text(new)
        if before is None or after is None:
            return None
        one, other = _contracts(before), _contracts(after)
        return [name for name in CONTRACTS if one.get(name) != other.get(name)]

    # -- the check -----------------------------------------------------------

    def _due(self, now: str) -> _Due:
        record = self._record
        mark = record.last(ROUND, CHECK, SKIPPED)
        if mark is None:
            return _Due()
        round_ = record.last(ROUND)
        owed: list[_Finding] = []
        if round_ is not None and mark.kind != SKIPPED:
            skipped = record.last(SKIPPED)
            sections = record.sections
            if skipped is None or sections.index(round_) > sections.index(skipped):
                # A check that named one is not made again, its auditor silent or not.
                named = {name for check in record.checks_of(round_) for name in check.verifies or ()}
                own = {finding.id for finding in round_.findings} - named
                owed = [each for each in record.to_verify() if each.serious_and_resolved and each.id in own]
        changed = self._changed_contracts(mark.read if mark.kind == ROUND else mark.settled, now)
        after = f"after round {round_.round}" if round_ is not None else "after the skipped review"
        since = {ROUND: self._called(mark), CHECK: f"the {self._called(mark)}"}.get(mark.kind, "the skipped review")
        whys = []
        if owed:
            whys.append(f"accepted, critical or redesign, and not verified: {', '.join(each.id for each in owed)}")
        if changed:
            whys.append(f"changed since: {', '.join(changed)}")
        if changed is None and not owed:
            return _Due(
                left_out=f"Nobody can tell whether a contract changed since {since}, so no check is made for it: the "
                "text of the story to compare with is gone or unknown."
            )
        if not whys:
            return _Due()
        why = "; ".join(whys)
        start = record.start_of_a_check()
        if start is None or self._text(start) is None:
            return _Due(
                left_out=f"The check {after} is left out ({why}): the text that the reviewers read is gone or unknown."
            )
        return _Due(why=why, start=start)

    # -- next ----------------------------------------------------------------

    def next(self) -> dict[str, Any]:
        """What to do next; the record is not changed."""
        if not (self._root / self._story).is_file():
            return {"action": "draft", "reason": "there is no story yet", "state": "no story yet"}
        now, record = self._now(), self._record
        opened = record.open
        if opened is not None:
            return self._to_record(opened, now)
        mark, taken = record.last(ROUND, SKIPPED), record.taken
        if mark is None:
            return self._answer("round", "no round has read the story", now)
        if taken != now:
            if self._text(taken) is None:
                message = self._no_auditor()
                reason = "the story changed since it was last taken in, and the text that it had is gone or unknown"
                return self._answer("round", reason, now, message)
            diff_file = f"{self._work}/story.diff"
            utils.atomic_write(store.review_folder(self._root, self._issue) / "story.diff", self._diff(str(taken), now))
            reason = "the story changed since it was last taken in: `keep` for wording, a round for anything else"
            return self._answer("judge-change", reason, now, diff_file=diff_file)
        asked = [each for each in record.findings if each.state == "open" and each.category in ("critical", "discuss")]
        due = self._due(now)
        if asked:
            reason = "a critical or discuss finding is open"
            return self._answer("ask", reason, now, due.left_out, findings=[each.shown() for each in asked])
        if due.why is not None:
            return self._answer("check", "the corrections are to be checked", now, why=due.why)
        aligned = record.last(ALIGNMENT)
        if aligned is None or record.sections.index(aligned) < record.sections.index(mark):
            reason = "the alignment check was not made since the last round or skipped review"
            return self._answer("align", reason, now, due.left_out)
        left = [each.shown() for each in record.findings if each.state in ("open", "left open")]
        return self._answer("finalize", "nothing is left", now, due.left_out, left_open=left)

    def _to_record(self, opened: _Section, now: str) -> dict[str, Any]:
        """The answer while ``opened`` is not recorded."""
        there = [agent for agent in opened.reviewers if self._report(agent).is_file()]
        left = [agent for agent in opened.reviewers if agent not in there]
        reason = f"{self._called(opened)} is open: record its findings once its reviewers gave their reports"
        if left:
            reason += "; start `run` only when it is not already running"
        reports = [f"{self._work}/reports/{agent}.md" for agent in there]
        return self._answer("record", reason, now, run=self._run(left), reports=reports)

    def _answer(self, action: str, reason: str, now: str, message: str | None = None, **more: Any) -> dict[str, Any]:
        said = {"message": message} if message else {}
        return {"action": action, "reason": reason, "state": self._state(now), **more, **said}

    def _state(self, now: str) -> str:
        """The status line of the planner, after its mode."""
        record, opened = self._record, self._record.open
        reviewed = record.last(ROUND, CHECK, SKIPPED)
        if opened is not None:
            changed, last = opened.read != now, f"{self._called(opened)}, not recorded yet"
        else:
            changed = record.last(ROUND, SKIPPED) is None or record.taken != now
            last = "none" if reviewed is None else self._called(reviewed)
        criticals = sum(each.category == "critical" and each.state == "open" for each in record.findings)
        since = "yes" if changed else "no"
        return f"story · changed since last review: {since} · last review: {last} · open criticals: {criticals}"

    @staticmethod
    def _called(section: _Section) -> str:
        return {ROUND: f"round {section.round}", CHECK: f"check after round {section.round}"}.get(
            section.kind, "skipped"
        )

    # -- the reviewers -------------------------------------------------------

    def _report(self, agent: str) -> Path:
        found: Path = store.report_file(store.review_folder(self._root, self._issue), agent)
        return found

    def _run(self, agents: list[str]) -> str | None:
        """The command that runs ``agents``, from the root of the worktree."""
        if not agents:
            return None
        runs = "".join(f" --run {agent} {self._work}/prompts/{agent}.md" for agent in agents)
        return f"SPHarness/sph SPHarness/scripts/run_reviewers.py --issue {self._issue}{runs}"

    def _open(self, heading: str, prompts: dict[str, str], now: str, *lines: str) -> dict[str, Any]:
        """Write the prompts, remove the earlier reports, and open the section ``heading``, whose reviewers they are."""
        folder = store.review_folder(self._root, self._issue)
        for agent, prompt in prompts.items():
            utils.atomic_write(store.prompt_file(folder, agent), prompt)
            self._report(agent).unlink(missing_ok=True)
        self._record.drop_the_open_one()
        self._record.add(heading, f"Reviewers: {', '.join(prompts)}", *lines, f"story_read: {now}")
        self._record.save()
        return {"run": self._run(list(prompts)), "next": self.next()}

    def _no_auditor(self) -> str | None:
        """What the user is told when the round that follows the last one runs without the delta auditor."""
        unread = self._record.unread()
        if not unread or self._text(unread[0].read) is not None:
            return None
        return (
            f"The round after round {unread[-1].round} runs without the delta auditor: the text that round "
            f"{unread[0].round} read is gone or unknown, so nobody checks one by one the corrections made since."
        )

    def _auditor_prompt(self, what: str, start: str, now: str, findings: list[_Finding]) -> str:
        listed = [
            f"- {each.id} ({each.category}) — {each.finding}\n  Answered: {each.note or '—'}" for each in findings
        ]
        return (
            "\n\n".join(
                [
                    f"You review {what} of the story `{self._story}`: the edits made since its text was last read.",
                    "## The findings to verify\n\n" + ("\n".join(listed) or "none"),
                    "## The diff\n\n" + (_fenced(self._diff(start, now), "diff") if start != now else "It is empty."),
                ]
            )
            + "\n"
        )

    # -- the commands --------------------------------------------------------

    def round(self, args: argparse.Namespace) -> dict[str, Any]:
        reviewers = _names(args.reviewers)
        wrong = [name for name in reviewers if name not in models.STEMS or reviewers.count(name) > 1]
        if not reviewers or wrong:
            raise _Refused(
                f"not the reviewers of a round: {', '.join(wrong) or 'none is named'}",
                "name each reviewer of your prompt once, apart by commas",
            )
        if DELTA in reviewers:
            raise _Refused(f"{DELTA} is not yours to name", "leave it out: the script adds it from round 2 on")
        now, record = self._now(), self._record
        unread = record.unread()
        number = max((section.round for section in record.recorded if section.kind == ROUND), default=0) + 1
        lines = [f"Review the story `{self._story}`, which you read yourself. This is round {number}."]
        if number > 1:
            lines.append(f"The review record, `{self._path}`, holds the earlier rounds: read it too.")
        prompts = dict.fromkeys(reviewers, "\n\n".join(lines) + "\n")
        with_issue = READ_THE_ISSUE.intersection(reviewers)
        if with_issue:
            body = f"\nThe body of the issue #{self._issue}:\n\n{_fenced(self._body(), 'markdown')}\n"
            prompts |= {agent: prompts[agent] + body for agent in reviewers if agent in with_issue}
        reader = reader_of_the_principles(reviewers)
        if reader and _changes_the_principles(self._text(now) or ""):
            prompts[reader] += self._open_issues()
        message = self._no_auditor()
        if unread and message is None:
            what = f"round {number}"
            prompts[DELTA] = self._auditor_prompt(what, str(unread[0].read), now, record.to_verify())
        answer = self._open(f"Round {number}", prompts, now)
        return {**answer, **({"message": message} if message else {})}

    def _body(self) -> str:
        """The body of the issue."""
        try:
            return str(utils.read_issue(self._issue, "body")["body"])
        except utils.IssueReadError as exc:
            raise _Refused(f"the issue #{self._issue} could not be read", "try again", detail=exc.detail) from None

    def _open_issues(self) -> str:
        """The open issues of the project but the task's own, for a reviewer that has no tool to read one. Each is
        there; a body is cut, shorter when they are many."""
        try:
            result = utils.run_gh(
                ["issue", "list", "--state", "open", "--limit", "1000", "--json", "number,title,body"], check=False
            )
            if result.returncode != 0:
                raise ValueError(utils.last_line(result))
            issues = [each for each in json.loads(result.stdout) if each["number"] != self._issue]
            room = min(ISSUE_BODY, ISSUE_BODIES // max(len(issues), 1))
            texts = []
            for each in issues:
                body = (each["body"] or "").strip()
                cut = body if len(body) <= room else f"{body[:room]} […]"
                texts.append(f"#{each['number']} — {each['title']}\n{cut}")
        except (OSError, ValueError, TypeError, KeyError) as exc:
            raise _Refused("the open issues could not be read", "try again", detail=str(exc)) from None
        listed = _fenced("\n\n".join(texts) or "none", "markdown")
        return f"\nThe other open issues of the project, a long body cut at `[…]`:\n\n{listed}\n"

    def check(self, _args: argparse.Namespace) -> dict[str, Any]:
        now, record = self._now(), self._record
        opened = record.open
        if opened is not None and opened.kind == ROUND:
            raise _Refused(f"{self._called(opened)} is open", "record its findings first")
        due = self._due(now)
        if due.why is None:
            raise _Refused(due.left_out or "no check is due", self._do_next())
        round_ = record.last(ROUND)
        number = round_.round if round_ is not None else 0
        findings = [each for each in record.to_verify() if each.serious_and_resolved]
        earlier = sum(section.kind == CHECK and section.round == number for section in record.recorded)
        heading = f"Check after round {number}{f' ({earlier + 1})' if earlier else ''}"
        prompt = self._auditor_prompt(f"a check, `## {heading}`,", due.start, now, findings)
        verifies = f"Verifies: {', '.join(each.id for each in findings) or 'none'}"
        return self._open(heading, {DELTA: prompt}, now, verifies)

    def record(self, args: argparse.Namespace) -> dict[str, Any]:
        opened = self._record.open
        if opened is None:
            raise _Refused("no round and no check is open", f"open one first: {self._do_next()}")
        given, without = _findings(sys.stdin.read()), _names(args.without or "")
        missing = [agent for agent in opened.reviewers if not self._report(agent).is_file()]
        if wrong := [agent for agent in without if agent not in missing]:
            raise _Refused(
                f"--without names a reviewer that gave its report, or that was not started: {', '.join(wrong)}",
                "name only the reviewers that gave no report",
                missing=missing,
            )
        if left := [agent for agent in missing if agent not in without]:
            raise _Refused(
                f"no report from {', '.join(left)}",
                "wait for its end, or run it again; to go on without it, name it in --without",
                run=self._run(left),
            )
        now = self._now()
        of_round = [each for each in self._record.findings if each.id.startswith(f"R{opened.round}-")]
        first = max((each.number for each in of_round), default=0) + 1
        rows = [
            f"| R{opened.round}-{number} | {_cell(each['reviewer'])} | {each['category']} | {_cell(each['finding'])} | "
            f"{_state_cell(each['state'], each['note'])} |"
            for number, each in enumerate(given, first)
        ]
        if without:
            opened.end_with(f"No report from: {', '.join(without)}")
        opened.end_with("\n".join([_TABLE, *rows]) if rows else "No findings.")
        opened.end_with(f"story_hash: {now}")
        return self._saved()

    def set(self, args: argparse.Namespace) -> dict[str, Any]:
        self._refuse_while_open()
        _check_state(args.id, args.state, args.note)
        record = self._record
        found = [(section, each) for section in record.sections for each in section.findings if each.id == args.id]
        if not found:
            raise _Refused(f"no finding {args.id} in the record", "take an id of the record")
        section, finding = found[-1]
        now = self._now()
        kept = section.lines[finding.line].rstrip().removesuffix("|")
        kept = kept[: len(kept) - len(_cells(section.lines[finding.line])[-1])]
        section.lines[finding.line] = f"{kept} {_state_cell(args.state, args.note)} |"
        if section is record.sections[-1] and section.hashes:
            self._rewrite_the_hash(section, now)
        else:
            record.take_in(now)
        return self._saved()

    def _rewrite_the_hash(self, section: _Section, now: str) -> None:
        """The answer to a finding of the last section belongs to it. The lines that edits settled by ``keep`` added
        under its own go with it, unless one changed a contract, which the next check compares with."""
        lines = section.hashes
        if len(lines) > 1 and self._changed_contracts(lines[0][1], lines[-1][1]) == []:
            for index, _ in reversed(lines[1:]):
                del section.lines[index]
            lines = lines[:1]
        section.lines[lines[-1][0]] = f"story_hash: {now}"

    def note(self, args: argparse.Namespace) -> dict[str, Any]:
        title, text = " ".join((args.title or "").split()), sys.stdin.read().strip()
        heading = "Alignment check" if args.alignment else "Review skipped" if args.review_skipped else ""
        if not heading and not title:
            raise _Refused("the section has no title", "give --title, --alignment or --review-skipped")
        if not heading and any(pattern.match(title) for _, pattern in _KINDS):
            raise _Refused(f"`{title}` is the heading of another command", "take another title")
        if not text:
            raise _Refused("the section has no text", "give its text on the standard input")
        lines = text.split("\n")
        misread = issue_links.fenced_lines([*lines, "after it"])[-1]
        for _, line in _lines_outside_code(lines):
            if re.match(r"#{1,2} |story_(hash|read):", line):
                misread = True
        if misread:
            raise _Refused(
                "the text would be read as another part of the record",
                "write no heading above `###` and no `story_hash:` line in it, and close its code blocks",
            )
        if not args.review_skipped:
            self._refuse_while_open()
        now = self._now()
        self._record.drop_the_open_one()
        full = f"{heading} — {title}" if heading and title else heading or title
        self._record.add(full, text, f"story_hash: {now}")
        return self._saved()

    def keep(self, _args: argparse.Namespace) -> dict[str, Any]:
        self._refuse_while_open()
        if not self._record.sections:
            raise _Refused("there is no record yet: nothing was reviewed", self._do_next())
        self._record.take_in(self._now())
        return self._saved()

    def _do_next(self) -> str:
        return f"run `{_SCRIPT} next --issue {self._issue}`, and do what it says"

    def _refuse_while_open(self) -> None:
        opened = self._record.open
        if opened is not None:
            raise _Refused(f"{self._called(opened)} is open", "record its findings first, then run this again")

    def _saved(self) -> dict[str, Any]:
        self._record.save()
        return {"next": self.next()}


def _state_cell(state: str, note: str) -> str:
    said = _cell(note)
    return f"{state} — {said}" if said else state


def _check_state(what: str, state: str, note: str) -> None:
    if state not in STATES:
        raise _Refused(f"{what}: `{state}` is no state", f"one of: {', '.join(STATES)}")
    if state in NEED_A_NOTE and not note.strip():
        raise _Refused(f"{what}: `{state}` needs its reason", "give it in the note")


def _findings(text: str) -> list[dict[str, str]]:
    """The findings given to ``record``, each one checked."""
    shape = f"a JSON list of objects, each with the texts {', '.join(FINDING_KEYS)}; [] when nothing was found"
    try:
        given = utils.strict_json(text)
    except ValueError as exc:
        raise _Refused("the findings are not JSON", shape, detail=str(exc)) from None
    if not isinstance(given, list):
        raise _Refused("the findings are not a list", shape)
    for number, each in enumerate(given, 1):
        what = f"finding {number}"
        if not isinstance(each, dict) or not all(isinstance(value, str) for value in each.values()):
            raise _Refused(f"{what} is not an object of texts", shape)
        each.setdefault("note", "")
        if set(each) != set(FINDING_KEYS):
            wrong = sorted(set(each) ^ set(FINDING_KEYS))
            raise _Refused(f"{what}: missing or unknown: {', '.join(wrong)}", shape)
        if each["category"] not in CATEGORIES:
            raise _Refused(f"{what}: `{each['category']}` is no category", f"one of: {', '.join(CATEGORIES)}")
        if not each["finding"].strip() or not each["reviewer"].strip():
            raise _Refused(f"{what} has no text or no reviewer", shape)
        _check_state(what, each["state"], each["note"])
    return given


# --------------------------------------------------------------------------- #
# The command line
# --------------------------------------------------------------------------- #


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise _Refused(f"bad arguments: {message}", f"see `{_SCRIPT} --help`")


def build_parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="plan_review.py", description="Keep the record of a plan's review, and say what to do next.")
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def command(name: str, said: str) -> argparse.ArgumentParser:
        added: argparse.ArgumentParser = commands.add_parser(name, help=said, description=said)
        added.add_argument("--issue", type=int, required=True, help="the task's issue number")
        return added

    command("next", "say what to do next")
    opened = command("round", "open a round, or open again the one that is not recorded")
    opened.add_argument("--reviewers", required=True, help="the reviewers of the lane, apart by commas")
    command("check", "open the check that is due")
    recorded = command("record", "record the findings of what is open, a JSON list on the standard input")
    recorded.add_argument("--without", help="the reviewers that gave no report, apart by commas")
    changed = command("set", "change the state of a finding")
    changed.add_argument("--id", required=True)
    changed.add_argument("--state", required=True, help=f"one of: {', '.join(STATES)}")
    changed.add_argument("--note", required=True, help=f"why; it may be empty, but for {' and '.join(NEED_A_NOTE)}")
    noted = command("note", "add a section, its text on the standard input")
    noted.add_argument("--title", help="its heading, or what follows the heading of the two options below")
    kind = noted.add_mutually_exclusive_group()
    kind.add_argument("--alignment", action="store_true", help="the questions and answers of the alignment check")
    kind.add_argument("--review-skipped", action="store_true", help="a review that the user skipped")
    command("keep", "take in a change of the story that needs no review")
    return parser


def _printed(answer: dict[str, Any], code: int) -> int:
    print(json.dumps(answer, indent=2, ensure_ascii=False))
    return code


def main(argv: list[str] | None = None) -> int:
    try:
        args = build_parser().parse_args(argv)
        names = task_names.require_names()
        review = _Review(utils.get_repo_root(), args.issue, names)
        if args.command == "next":
            return _printed(review.next(), 0)
        return _printed(getattr(review, args.command)(args), 0)
    except _Refused as refused:
        return _printed(refused.answer, 1)
    except _Unreadable as exc:
        return _printed({"error": "the review record cannot be read", "detail": str(exc)}, 2)


if __name__ == "__main__":
    harness_env.warn_outside()
    sys.exit(main())
