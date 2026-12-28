"""Tests for ``SPHarness/scripts/plan_review.py``, the one writer of the record of a plan's review.

A planner runs its commands and does what ``next`` says; people read the record. So the tests prove the commands, their
refusals and exit codes, the order of the actions, the form of the record, the prompts that the reviewers get, when a
check is due, and what becomes of a record written by hand.

Every test drives ``main()`` in a real git repository, the sample project, whose ``gh`` is replaced: each call starts
from the files alone, as a new session does.
"""

from __future__ import annotations

import io
import json
import re
import subprocess
import sys
from collections.abc import Callable
from types import ModuleType
from typing import Any

import pytest

from SPHarness.tests._paths import HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_NAMES, Sample

ISSUE = 7
STORY = SAMPLE_NAMES.story_path(ISSUE)
RECORD = SAMPLE_NAMES.plan_review_path(ISSUE)
FOLDER = SAMPLE_NAMES.review_dir(ISSUE)
PLANNER, PROXY, GUARDIAN = "sph-plan-concrete-planner", "sph-plan-dev-proxy", "sph-plan-scope-guardian"
DELTA = "sph-plan-delta-auditor"
GONE = "0" * 39 + "1"


def rid(number: int) -> str:
    """The id of a finding of round 1."""
    return f"R1-{number}"


PLAN = """\
# SMP-7 — A task

## Problem

Something is slow.

## Contracts

- `tool --fast` answers in a second.

```bash
## a comment, not a heading
tool --fast
```

- Exit 0.

## Design

A cache.
"""
DIAGNOSIS = """\
# SMP-7 — A bug

## Symptom

It stops.

## Root cause

`a.py` divides by zero.

## Fix plan

Test the divisor in `a.py`.

## Acceptance

- `test_a_zero` fails today.

## Iceberg check

Local.
"""


class Review:
    """The planner's side: the story, the commands, and the reports of the reviewers."""

    def __init__(self, sample: Sample, module: ModuleType, patch: pytest.MonkeyPatch, capsys: Any) -> None:
        self.root = sample.main
        self.sample = sample
        self._module, self._patch, self._capsys = module, patch, capsys

    # -- the files -----------------------------------------------------------

    @property
    def record(self) -> str:
        return (self.root / RECORD).read_text(encoding="utf-8")

    @record.setter
    def record(self, text: str) -> None:
        (self.root / RECORD).parent.mkdir(parents=True, exist_ok=True)
        (self.root / RECORD).write_text(text, encoding="utf-8")

    @property
    def story(self) -> str:
        return (self.root / STORY).read_text(encoding="utf-8")

    @story.setter
    def story(self, text: str) -> None:
        (self.root / STORY).parent.mkdir(parents=True, exist_ok=True)
        (self.root / STORY).write_text(text, encoding="utf-8")

    def edit(self, old: str, new: str) -> None:
        assert old in self.story
        self.story = self.story.replace(old, new)

    def hash(self) -> str:
        """The hash of the story, as git gives it, its text not kept."""
        return self.sample.git("hash-object", STORY).stdout.strip()

    def forget(self, text_hash: str) -> None:
        """Git drops a text that nothing names, as it does after two weeks."""
        (self.root / ".git" / "objects" / text_hash[:2] / text_hash[2:]).unlink()

    def prompt(self, agent: str) -> str:
        return (self.root / FOLDER / "prompts" / f"{agent}.md").read_text(encoding="utf-8")

    def report(self, *agents: str) -> None:
        for agent in agents:
            path = self.root / FOLDER / "reports" / f"{agent}.md"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("No findings.\n", encoding="utf-8")

    # -- the commands --------------------------------------------------------

    def call(self, *args: str, given: str = "") -> tuple[int, dict[str, Any]]:
        self._patch.setattr(sys, "stdin", io.StringIO(given))
        command, *options = args
        code = self._module.main([command, "--issue", str(ISSUE), *options])
        return code, json.loads(self._capsys.readouterr().out)

    def __call__(self, *args: str, given: str = "") -> dict[str, Any]:
        code, answer = self.call(*args, given=given)
        assert code == 0, answer
        return answer

    def refused(self, *args: str, given: str = "") -> dict[str, Any]:
        """The answer of a refused command, which changed nothing in the record."""
        path = self.root / RECORD
        before = path.read_bytes() if path.exists() else None
        code, answer = self.call(*args, given=given)
        assert code == 1, answer
        assert set(answer) >= {"error", "hint"}
        assert (path.read_bytes() if path.exists() else None) == before
        return answer

    def action(self) -> str:
        return str(self("next")["action"])

    # -- the steps -----------------------------------------------------------

    def save(self, *findings: dict[str, str], without: str = "") -> dict[str, Any]:
        return self("record", *(["--without", without] if without else []), given=json.dumps(findings))

    def round(self, *findings: dict[str, str], edit: Callable[[], None] | None = None) -> dict[str, Any]:
        """A whole round of the concrete planner, whose findings ``edit`` corrects; the answer of ``record``."""
        self("round", "--reviewers", PLANNER)
        self.report(PLANNER, DELTA)
        if edit is not None:
            edit()
        return self.save(*findings)

    def check(self, *findings: dict[str, str], edit: Callable[[], None] | None = None) -> dict[str, Any]:
        self("check")
        self.report(DELTA)
        if edit is not None:
            edit()
        return self.save(*findings)


def finding(
    category: str = "improve", state: str = "resolved", text: str = "A title", note: str = ""
) -> dict[str, str]:
    if state in ("rejected", "left open") and not note:
        note = "a reason"
    return {"reviewer": "concrete-planner", "category": category, "finding": text, "state": state, "note": note}


@pytest.fixture
def review(sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Review:
    """The review of a plan that no round has read, in the sample."""
    import plan_review  # type: ignore[import-not-found]

    monkeypatch.chdir(sample.main)
    monkeypatch.setattr(plan_review.utils, "read_issue", lambda issue, fields: {fields: f"The body of #{issue}."})
    found = Review(sample, plan_review, monkeypatch, capsys)
    found.story = PLAN
    return found


# --------------------------------------------------------------------------- #
# A whole review
# --------------------------------------------------------------------------- #


def test_a_review_runs_with_no_record_written_by_hand(review: Review) -> None:
    """The commands in their order, what ``next`` says after each, and the record that they leave."""
    assert review("next")["action"] == "round"
    opened = review("round", "--reviewers", f"{PLANNER},{GUARDIAN}")
    first = review.hash()
    assert opened["next"]["action"] == "record"
    assert opened["run"] == opened["next"]["run"]

    review.report(PLANNER, GUARDIAN)
    review.edit("A cache.", "A cache, bounded.")
    asked = review.save(finding("critical", note="Design"), finding("discuss", "open", "Which bound?"))
    assert asked["next"]["action"] == "ask"
    assert [each["id"] for each in asked["next"]["findings"]] == [rid(2)]

    review.edit("bounded", "bounded to 100")
    answered = review("set", "--id", rid(2), "--state", "resolved", "--note", "the user: 100")
    assert answered["next"]["action"] == "check"
    settled = review.hash()

    assert review("check")["next"]["action"] == "record"
    review.report(DELTA)
    assert review.save()["next"]["action"] == "align"
    last = review("note", "--alignment", given="1. The approach. — The user: the plan's choice.")["next"]
    assert (last["action"], last["left_open"]) == ("finalize", [])

    assert review.record == (
        f"""\
# {SAMPLE_NAMES.ref(ISSUE)} — plan review

## Round 1

Reviewers: {PLANNER}, {GUARDIAN}

story_read: {first}

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| {rid(1)} | concrete-planner | critical | A title | resolved — Design |
| {rid(2)} | concrete-planner | discuss | Which bound? | resolved — the user: 100 |

story_hash: {settled}

## Check after round 1

Reviewers: {DELTA}

Verifies: {rid(1)}

story_read: {settled}

No findings.

story_hash: {settled}

## Alignment check

1. The approach. — The user: the plan's choice.

story_hash: {settled}
"""
    )


def test_with_no_story_there_is_only_a_draft_to_write(review: Review) -> None:
    (review.root / STORY).unlink()
    assert review.action() == "draft"
    for command in (["round", "--reviewers", PLANNER], ["note", "--review-skipped"], ["keep"]):
        review.refused(*command, given="a text")


@pytest.mark.parametrize("before", ["nothing", "a due check", "an open round", "an open check"])
def test_a_skipped_review_leaves_the_alignment_check_alone(review: Review, before: str) -> None:
    """It takes the place of what is open, and a wording edit brings nothing back."""
    if before == "an open round":
        review("round", "--reviewers", PLANNER)
    elif before != "nothing":
        assert review.round(finding("critical"))["next"]["action"] == "check"
    if before == "an open check":
        review("check")
    skipped = review("note", "--review-skipped", given="The user: no review.")
    assert skipped["next"]["action"] == "align"
    assert "story_read" not in review.record or before.endswith("check")
    assert "## Check after" not in review.record
    review("note", "--alignment", given="None.")
    review.edit("Something is slow.", "Something is too slow.")
    assert review.action() == "judge-change"
    assert review("keep")["next"]["action"] == "finalize"


def test_after_a_skipped_review_a_changed_contract_is_checked(review: Review) -> None:
    """With no round before it too: what the auditor reads starts from the story that the user would not have reviewed."""
    review("note", "--review-skipped", given="The user: no review.")
    review.edit("in a second", "in two seconds")
    assert review("note", "--alignment", given="Two seconds.")["next"]["action"] == "check"
    review("check")
    assert "+- `tool --fast` answers in two seconds." in review.prompt(DELTA)
    review.report(DELTA)
    assert review.save()["next"]["action"] == "finalize"


def test_a_second_check_with_no_round_before_it_verifies_the_first_ones_findings(review: Review) -> None:
    review("note", "--review-skipped", given="The user: no review.")
    review.edit("in a second", "in two seconds")
    assert review("keep")["next"]["action"] == "check"
    review.check(finding("critical"), finding(), edit=lambda: review.edit("A cache.", "A bounded cache."))
    review.edit("- Exit 0.", "- Exit 3.")
    assert review("note", "--alignment", given="Exit 3.")["next"]["action"] == "check"
    review("check")
    [name] = re.findall(r"R0-\d", review.prompt(DELTA))
    assert f"Verifies: {name}\n" in review.record and "+A bounded cache." in review.prompt(DELTA)


def test_a_check_after_a_skipped_review_verifies_what_came_before_it_too(review: Review) -> None:
    """Its corrections made no check due, but one that runs for a changed contract is given them."""
    review.round(finding("critical"))
    assert review("note", "--review-skipped", given="The user: no more review.")["next"]["action"] == "align"
    review.edit("in a second", "in two seconds")
    after = review("note", "--alignment", given="Two seconds.")["next"]
    assert after["action"] == "check" and rid(1) not in after["why"]
    review("check")
    assert f"- {rid(1)} " in review.prompt(DELTA)


def test_the_users_review_opens_a_round_at_any_moment(review: Review) -> None:
    """Even with a check open, of which nothing was recorded: the round holds the auditor, and its findings."""
    review.round(finding("critical"))
    review("check")
    review("round", "--reviewers", PLANNER)
    assert re.findall(r"^## .*", review.record, re.MULTILINE) == ["## Round 1", "## Round 2"]
    assert rid(1) in review.prompt(DELTA)


def test_a_round_that_nobody_recorded_is_opened_again_under_its_number(review: Review) -> None:
    review("round", "--reviewers", PLANNER)
    review.edit("A cache.", "No cache.")
    review("round", "--reviewers", PROXY)
    assert review.record.count("## Round 1") == 1
    assert f"Reviewers: {PROXY}\n\nstory_read: {review.hash()}" in review.record


def test_the_status_line_says_where_the_story_stands(review: Review) -> None:
    def state() -> str:
        return str(review("next")["state"])

    assert state() == "story · changed since last review: yes · last review: none · open criticals: 0"
    review.round(finding("critical", "open"))
    assert state() == "story · changed since last review: no · last review: round 1 · open criticals: 1"
    review.edit("Something", "A thing")
    assert "changed since last review: yes" in state()


# --------------------------------------------------------------------------- #
# What is open, and the reviewers
# --------------------------------------------------------------------------- #


def test_the_command_runs_the_reviewers_that_have_no_report(review: Review) -> None:
    """For a session that resumes in the middle: ``null`` once every report is there."""
    opened = review("round", "--reviewers", f"{PLANNER},{PROXY}")
    prompts = f"{FOLDER}/prompts"
    assert opened["run"] == (
        f"python SPHarness/scripts/run_reviewers.py --issue {ISSUE} "
        f"--run {PLANNER} {prompts}/{PLANNER}.md --run {PROXY} {prompts}/{PROXY}.md"
    )
    review.report(PLANNER)
    halfway = review("next")
    assert (halfway["action"], halfway["reports"]) == ("record", [f"{FOLDER}/reports/{PLANNER}.md"])
    assert PLANNER not in halfway["run"] and PROXY in halfway["run"]
    review.report(PROXY)
    assert review("next")["run"] is None


def test_a_report_of_an_earlier_round_or_check_never_counts(review: Review) -> None:
    review.report(PLANNER)
    review("round", "--reviewers", PLANNER)
    review.refused("record", given="[]")
    review.report(PLANNER, DELTA)
    review.save(finding("critical"))
    review("check")
    review.refused("record", given="[]")
    review.report(DELTA)
    review.save()
    review("round", "--reviewers", PLANNER)
    assert review("next")["reports"] == []


def test_a_reviewer_with_no_report_is_named_and_the_record_says_it(review: Review) -> None:
    review("round", "--reviewers", f"{PLANNER},{PROXY}")
    review.report(PLANNER)
    assert PROXY in json.dumps(review.refused("record", given="[]"))
    review.refused("record", "--without", PLANNER, given="[]")  # it gave one
    review.refused("record", "--without", GUARDIAN, given="[]")  # it was not in the round
    review.save(without=PROXY)
    assert f"No report from: {PROXY}\n" in review.record


def test_each_reviewer_gets_what_it_reads_and_no_more(review: Review) -> None:
    """The issue's body for the one that compares with it; the record from round 2 on."""
    review("round", "--reviewers", f"{PLANNER},{GUARDIAN}")
    for agent, has_body in ((PLANNER, False), (GUARDIAN, True)):
        prompt = review.prompt(agent)
        assert STORY in prompt and RECORD not in prompt
        assert ("The body of #7." in prompt) is has_body
    review.report(PLANNER, GUARDIAN)
    review.save()
    review("round", "--reviewers", "sph-diag-fix-minimalist")
    prompt = review.prompt("sph-diag-fix-minimalist")
    assert STORY in prompt and RECORD in prompt and "The body of #7." in prompt


def test_an_issue_that_cannot_be_read_opens_no_round(review: Review, monkeypatch: pytest.MonkeyPatch) -> None:
    import plan_review  # type: ignore[import-not-found]

    def failing(issue: int, fields: str) -> dict[str, str]:
        raise plan_review.utils.IssueReadError("Failed to fetch issue #7", "no network")

    monkeypatch.setattr(plan_review.utils, "read_issue", failing)
    review.refused("round", "--reviewers", GUARDIAN)
    assert not (review.root / RECORD).exists()


CHANGES_THE_PAGE = PLAN.replace("- Exit 0.\n", "- `docs/product/principles.md`: the agreed text.\n")


@pytest.mark.parametrize(
    ("story", "roster", "reader"),
    [
        (CHANGES_THE_PAGE, (PLANNER, GUARDIAN, PROXY), PROXY),
        (CHANGES_THE_PAGE, (PLANNER, GUARDIAN), PLANNER),  # a factory task's
        (PLAN + "\n## Impact list\n\nA table.\n", (PLANNER, GUARDIAN, PROXY), PROXY),
        (PLAN, (PLANNER, GUARDIAN, PROXY), None),
        (DIAGNOSIS + "\n`docs/product/principles.md`\n", ("sph-diag-fix-minimalist",), None),
    ],
)
def test_the_reviewer_of_the_principles_gets_the_open_issues_when_the_plan_changes_the_page(
    review: Review, monkeypatch: pytest.MonkeyPatch, story: str, roster: tuple[str, ...], reader: str | None
) -> None:
    """It has no tool that reads an issue. Every open issue is there, a long body cut, but for the task's own."""
    import plan_review  # type: ignore[import-not-found]

    listed = [{"number": number, "title": f"Title {number}", "body": "é" * 5000} for number in (ISSUE, 8, 9)]
    asked: list[list[str]] = []

    def gh(args: list[str], **_: Any) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        return subprocess.CompletedProcess(args, 0, json.dumps(listed), "")

    monkeypatch.setattr(plan_review.utils, "run_gh", gh)
    review.story = story
    review("round", "--reviewers", ",".join(roster))
    assert [agent for agent in roster if "Title 8" in review.prompt(agent)] == ([reader] if reader else [])
    assert len(asked) == (reader is not None)
    if reader:
        prompt = review.prompt(reader)
        assert "#8" in prompt and "#9" in prompt and "Title 7" not in prompt
        assert "é" * 5000 not in prompt


def test_open_issues_that_cannot_be_read_open_no_round(review: Review, monkeypatch: pytest.MonkeyPatch) -> None:
    import plan_review  # type: ignore[import-not-found]

    monkeypatch.setattr(
        plan_review.utils, "run_gh", lambda args, **_: subprocess.CompletedProcess(args, 1, "", "no network")
    )
    review.story = CHANGES_THE_PAGE
    review.refused("round", "--reviewers", f"{PLANNER},{PROXY}")
    assert not (review.root / RECORD).exists()


@pytest.mark.parametrize("reviewers", ["sph-plan-nobody", DELTA, "", f"{PLANNER},{PLANNER}"])
def test_a_round_refuses_reviewers_that_it_cannot_run(review: Review, reviewers: str) -> None:
    """A name that is no agent's, the auditor that the script adds by itself, none, one twice."""
    review.refused("round", "--reviewers", reviewers)


# --------------------------------------------------------------------------- #
# The delta auditor's prompt
# --------------------------------------------------------------------------- #


def test_a_second_process_gives_the_auditor_the_diff_and_the_findings(review: Review) -> None:
    """Round, check, edit, round, each command a process of its own with nothing but the worktree."""

    def run(*args: str, given: str = "") -> None:
        command, *options = args
        script = HARNESS_SCRIPTS / "plan_review.py"
        done = subprocess.run(
            [sys.executable, str(script), command, "--issue", str(ISSUE), *options],
            cwd=review.root,
            env=review.sample.env,
            input=given,
            text=True,
            capture_output=True,
            check=False,
        )
        assert done.returncode == 0, (done.stdout, done.stderr)

    run("round", "--reviewers", PLANNER)
    review.report(PLANNER)
    review.edit("A cache.", "A bounded cache.")
    fixed = [
        finding("critical", text="No bound"),
        finding(text="A wording"),
        finding("clarify", "resolved (note)", "A detail"),
        finding("redesign", "rejected", "Another way"),
    ]
    run("record", given=json.dumps(fixed))
    run("check")
    prompt = review.prompt(DELTA)
    assert "-A cache." in prompt and "+A bounded cache." in prompt
    assert "## Check after round 1" in prompt
    assert re.findall(r"R1-\d", prompt) == [rid(1)] and "No bound" in prompt
    assert RECORD not in prompt

    review.report(DELTA)
    review.edit("A bounded cache.", "A cache of 100.")
    run("record", given=json.dumps([finding(text="Which bound")]))
    review.edit("Something is slow.", "Everything is slow.")
    run("round", "--reviewers", PLANNER)
    prompt = review.prompt(DELTA)
    # From the text that round 1 read: it holds the corrections of the check's findings too.
    assert all(line in prompt for line in ("-A cache.", "+A cache of 100.", "+Everything is slow."))
    assert re.findall(r"R1-\d", prompt) == [rid(2), rid(5)]
    assert f"Reviewers: {PLANNER}, {DELTA}" in review.record


def test_a_check_with_no_report_verified_nothing(review: Review) -> None:
    """The user goes on without its auditor: no other check becomes due for it, and the next round verifies."""
    review.round(finding("critical"))
    review("check")
    assert review.save(without=DELTA)["next"]["action"] == "align"
    review("round", "--reviewers", PLANNER)
    assert f"- {rid(1)} " in review.prompt(DELTA)
    review.report(PLANNER, DELTA)
    review.save()
    review("round", "--reviewers", PLANNER)
    assert rid(1) not in review.prompt(DELTA)


def test_the_check_after_one_with_no_report_is_shown_the_earlier_correction_too(review: Review) -> None:
    review.round(finding("critical"), edit=lambda: review.edit("A cache.", "A bounded cache."))
    review("check")
    review.save(without=DELTA)
    review.edit("in a second", "in two seconds")
    review("note", "--alignment", given="Two seconds.")
    review.check()
    prompt = review.prompt(DELTA)
    assert all(line in prompt for line in (f"- {rid(1)} ", "+A bounded cache.", "answers in two seconds"))
    review.edit("in two seconds", "in three seconds")
    review("keep")
    review("check")
    prompt = review.prompt(DELTA)  # the second one gave its report: from the text that it read
    assert rid(1) not in prompt and "bounded" not in prompt and "+- `tool --fast` answers in three seconds." in prompt


@pytest.mark.parametrize("by", ["round", "check"])
def test_what_the_auditor_of_a_round_did_not_report_on_goes_to_the_next(review: Review, by: str) -> None:
    """Whichever runs next, a round or a check; none runs for that alone."""
    review.round(finding("critical"), edit=lambda: review.edit("A cache.", "A bounded cache."))
    review("round", "--reviewers", PLANNER)
    review.report(PLANNER)
    review.edit("- Exit 0.", "- Exit 0 or 1.")
    assert review.save(finding(), without=DELTA)["next"]["action"] == "check"  # for the contract
    if by == "round":
        review("round", "--reviewers", PLANNER)
    else:
        assert rid(1) not in review("next")["why"]
        review("check")
    prompt = review.prompt(DELTA)
    assert all(line in prompt for line in (f"- {rid(1)} ", "+A bounded cache.", "+- Exit 0 or 1."))
    assert ("- R2" + "-1 " in prompt) == (by == "round")  # an improvement is no business of a check
    if by == "round":
        review.report(PLANNER, DELTA)
        assert review.save()["next"]["action"] == "align"
        review("round", "--reviewers", PLANNER)
        assert "to verify\n\nnone" in review.prompt(DELTA)


def test_the_auditor_is_told_when_there_is_nothing_to_verify(review: Review) -> None:
    review.round(finding("critical", "rejected"))
    review("round", "--reviewers", PLANNER)
    assert not re.search(r"R1-\d", review.prompt(DELTA))
    assert "none" in review.prompt(DELTA)


# --------------------------------------------------------------------------- #
# When a check is due
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("category", "state", "due"),
    [
        ("critical", "resolved", True),
        ("redesign", "resolved", True),
        ("improve", "resolved", False),
        ("critical", "rejected", False),
        ("critical", "left open", False),
        ("redesign", "open", False),
    ],
)
def test_an_accepted_critical_or_redesign_finding_is_checked_once(
    review: Review, category: str, state: str, due: bool
) -> None:
    after = review.round(finding(category, state), edit=lambda: review.edit("A cache.", "Two caches."))["next"]
    assert after["action"] == ("check" if due else "align")
    if due:
        assert rid(1) in after["why"]
        assert review.check()["next"]["action"] == "align"
    review.refused("check")


@pytest.mark.parametrize(
    ("story", "old", "new", "due"),
    [
        (PLAN, "answers in a second", "answers in a minute", True),
        (PLAN, "- Exit 0.", "- Exit 1.", True),  # after a heading that is inside a code block
        (PLAN.replace("## Contracts", "- ```bash\n  ls\n  ```\n\n## Contracts"), "- Exit 0.", "- Exit 1.", True),
        (PLAN, "A cache.", "No cache.", False),
        (DIAGNOSIS, "divides by zero", "divides by nothing", True),
        (DIAGNOSIS, "Test the divisor", "Refuse the divisor", True),
        (DIAGNOSIS, "fails today", "failed today", True),
        (DIAGNOSIS, "It stops.", "It hangs.", False),
        (DIAGNOSIS, "Local.", "Wider.", False),
    ],
)
def test_a_changed_contract_is_checked_whatever_the_finding(
    review: Review, story: str, old: str, new: str, due: bool
) -> None:
    review.story = story
    after = review.round(finding(), edit=lambda: review.edit(old, new))["next"]
    assert after["action"] == ("check" if due else "align")


def test_the_corrections_of_a_checks_own_findings_open_no_other(review: Review) -> None:
    """Those made before its ``record``, and those of an answer to one of them, a wording edit in between."""
    review.round(finding("critical"))
    after = review.check(
        finding("critical"), finding("discuss", "open"), edit=lambda: review.edit("in a second", "in two seconds")
    )
    assert after["next"]["action"] == "ask"
    review.edit("Something", "A thing")
    review("keep")
    review.edit("in two seconds", "in three seconds")
    assert review("set", "--id", rid(3), "--state", "resolved", "--note", "three")["next"]["action"] == "align"


@pytest.mark.parametrize("by", ["alignment", "keep", "set"])
def test_a_contract_changed_after_a_check_is_checked_again(review: Review, by: str) -> None:
    """The second check of a round says so in its heading, and its findings go on with the ids of the round."""
    review.round(finding("critical"), finding())
    review.check(finding())
    review.edit("- Exit 0.", "- Exit 3.")
    after = {
        "alignment": lambda: review("note", "--alignment", given="Exit 3."),
        "keep": lambda: review("keep"),
        "set": lambda: review("set", "--id", rid(2), "--state", "resolved", "--note", "exit 3"),
    }[by]()
    assert after["next"]["action"] == "check"
    after = review.check(finding(text="One more"))
    assert "## Check after round 1 (2)\n" in review.record
    assert f"| {rid(4)} | concrete-planner | improve | One more |" in review.record
    assert after["next"]["action"] == ("finalize" if by == "alignment" else "align")


def test_a_checks_finding_reopened_late_has_its_contract_change_checked(review: Review) -> None:
    review.round(finding("critical"))
    review.check(finding("critical", "rejected"))
    assert review("note", "--alignment", given="Reopen it.")["next"]["action"] == "finalize"
    review.edit("- Exit 0.", "- Exit 3.")
    after = review("set", "--id", rid(2), "--state", "resolved", "--note", "exit 3")["next"]
    assert (after["action"], after["why"]) == ("check", "changed since: Contracts")


def test_a_contract_that_a_kept_edit_changed_stays_due_after_an_answer(review: Review) -> None:
    """The answer to a finding of the check settles its own correction, not the edit before it."""
    review.round(finding("critical"))
    review.check(finding("discuss", "open"))
    review.edit("- Exit 0.", "- Exit 3.")
    review("keep")
    after = review("set", "--id", rid(2), "--state", "rejected", "--note", "no")
    assert after["next"]["action"] == "check"


# --------------------------------------------------------------------------- #
# A story that changed outside the review
# --------------------------------------------------------------------------- #


def test_a_changed_story_is_shown_and_kept(review: Review) -> None:
    review.round()
    review.edit("Something is slow.", "Something is too slow.")
    before = review.record
    shown = review("next")
    assert shown["action"] == "judge-change"
    assert shown["diff_file"] == f"{FOLDER}/story.diff"
    assert "+Something is too slow." in (review.root / shown["diff_file"]).read_text(encoding="utf-8")
    assert review.record == before
    assert review("keep")["next"]["action"] == "align"
    assert review.record.rstrip().splitlines()[-1] == f"story_hash: {review.hash()}"


def test_when_the_earlier_text_is_gone_a_round_runs_without_the_auditor(review: Review) -> None:
    review.round(finding())
    review.forget(review.hash())
    review.edit("Something", "A thing")
    shown = review("next")
    assert shown["action"] == "round" and shown["message"]
    opened = review("round", "--reviewers", PLANNER)
    assert opened["message"]
    assert DELTA not in opened["run"] and f"Reviewers: {PLANNER}\n\nstory_read" in review.record.split("## Round 2")[1]


def test_a_due_check_whose_text_is_gone_is_left_out_and_said(review: Review) -> None:
    read = review.hash()
    after = review.round(finding("critical"), edit=lambda: review.edit("A cache.", "No cache."))
    assert after["next"]["action"] == "check" and "message" not in after["next"]
    review.forget(read)
    left_out = review("next")
    assert left_out["action"] == "align" and left_out["message"]
    review.refused("check")
    assert review("note", "--alignment", given="None.")["next"]["message"]


# --------------------------------------------------------------------------- #
# Nothing is lost or invented
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "given",
    [
        "not json",
        "{}",
        '["a finding"]',
        json.dumps([finding("major")]),
        json.dumps([finding(state="done")]),
        json.dumps([finding(state="rejected", note=" ") | {"note": ""}]),
        json.dumps([finding(state="left open") | {"note": ""}]),
        json.dumps([finding(text=" ")]),
        json.dumps([finding() | {"severity": "high"}]),
        json.dumps([{"finding": "A title"}]),
        json.dumps([finding(), finding(text="\ud800")]),
    ],
)
def test_findings_that_cannot_be_recorded_are_refused_whole(review: Review, given: str) -> None:
    review("round", "--reviewers", PLANNER)
    review.report(PLANNER)
    review.refused("record", given=given)


def test_nothing_else_is_taken_in_while_a_round_or_a_check_is_open(review: Review) -> None:
    def all_refused() -> None:
        review.refused("set", "--id", rid(1), "--state", "resolved", "--note", "")
        review.refused("note", "--title", "A remark", given="a text")
        review.refused("note", "--alignment", given="a text")
        review.refused("keep")

    review.round(finding("critical"))
    review("check")
    all_refused()
    review.report(DELTA)
    review.save()
    review("round", "--reviewers", PLANNER)
    all_refused()
    review.refused("check")


def test_a_command_with_nothing_to_act_on_is_refused(review: Review) -> None:
    review.refused("record", given="[]")
    review.refused("check")
    review.refused("keep")
    review.round(finding())
    review.refused("record", given="[]")
    review.refused("set", "--id", rid(9), "--state", "resolved", "--note", "")
    review.refused("set", "--id", rid(1), "--state", "rejected", "--note", "")
    review.refused("set", "--id", rid(1), "--state", "done", "--note", "a")
    review.refused("note", "--alignment", given="  \n")
    review.refused("note", given="a text")
    review.refused("unknown")


def test_a_hint_gives_a_command_that_runs(review: Review) -> None:
    hints = [review.refused(command, given="[]")["hint"] for command in ("record", "keep")]
    review.round()
    for hint in [*hints, review.refused("check")["hint"]]:
        found = re.search(r"`python SPHarness/scripts/plan_review.py (.+?)`", hint)
        assert found is not None and review._module.main(found[1].split()) == 0
        review._capsys.readouterr()


@pytest.mark.parametrize(
    ("title", "text"),
    [
        ("Round 4", "a text"),
        ("Check after round 1", "a text"),
        ("Alignment check", "a text"),
        ("A remark", "## Round 4"),
        ("A remark", f"story_hash: {GONE}"),
        ("A remark", "```\nnever closed"),
    ],
)
def test_a_note_cannot_pass_for_another_part_of_the_record(review: Review, title: str, text: str) -> None:
    review.round()
    review.refused("note", "--title", title, given=text)


def test_a_note_may_hold_what_only_looks_like_the_record(review: Review) -> None:
    """A heading in a code block, a table of answers that names findings; the title lengthens the heading."""
    review.round(finding("discuss", "open"))
    text = f"```\n## Round 4\n```\n\n| {rid(1)} | the answer |\n|---|---|"
    review("note", "--title", "A remark", given=text)
    assert f"## A remark\n\n{text}\n\nstory_hash:" in review.record
    assert review.action() == "ask"
    review("set", "--id", rid(1), "--state", "left open", "--note", "the user goes on")
    last = review("note", "--alignment", "--title", "after the reopening", given="None.")["next"]
    assert re.search(r"^## Alignment check\b.*after the reopening", review.record, re.MULTILINE)
    assert (last["action"], [each["id"] for each in last["left_open"]]) == ("finalize", [rid(1)])


def test_a_finding_is_read_back_as_it_was_given(review: Review) -> None:
    text = "a | b \\| c \\ d\\\\ `x\\n`\nsecond line\r\nthird — with a dash |"
    review.round(finding("discuss", "open", text, "n | 1 — 2"))
    [asked] = review("next")["findings"]
    assert asked["finding"] == "a | b \\| c \\ d\\\\ `x\\n` second line third — with a dash |"
    assert asked["note"] == "n | 1 — 2"
    row = next(line for line in review.record.splitlines() if line.startswith(f"| {rid(1)}"))
    review("set", "--id", rid(1), "--state", "open", "--note", "later")
    assert f"{row.rpartition(' open — ')[0]} open — later |" in review.record


# --------------------------------------------------------------------------- #
# A record written by hand
# --------------------------------------------------------------------------- #

BY_HAND = f"""\
# SMP-7 — plan review record

Some words.

## Round 1

Reviewers: concrete-planner, dev-proxy. No `redesign`.

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| {rid(1)} | dev-proxy | {{category}} | A \\| B | {{state}} |
| {rid(2)} | dev-proxy | improve (raised) | C | resolved (D4, the last criterion) |
| — | dev-proxy | — | no finding |
"""


def _by_hand(category: str = "improve", state: str = "resolved (Design)", taken: str | None = None) -> str:
    return BY_HAND.format(category=category, state=state) + (f"\nstory_hash: {taken}\n" if taken else "")


def test_a_record_written_by_hand_goes_on(review: Review) -> None:
    """Its rounds, rows and hash count, its text stays, and the next round has the next number and no auditor."""
    review.record = before = _by_hand(taken=review.hash())
    assert review.action() == "align"
    opened = review("round", "--reviewers", PLANNER)
    assert opened["message"] and DELTA not in opened["run"]
    assert review.record.startswith(before)
    assert review.record[len(before) :].lstrip().startswith("## Round 2\n")


def test_a_round_with_rows_and_no_hash_is_not_opened_again(review: Review) -> None:
    """The session that wrote it was triaging it: its finding is answered, and the story taken in, by ``set``."""
    review.record = _by_hand("discuss", "open")
    assert review.action() == "round"
    review.refused("record", given="[]")
    answered = review("set", "--id", rid(1), "--state", "resolved", "--note", "the user: B")
    assert f"| {rid(1)} | dev-proxy | discuss | A \\| B | resolved — the user: B |" in review.record
    assert answered["next"]["action"] == "align"
    review("round", "--reviewers", PLANNER)
    assert "## Round 2\n" in review.record


def test_a_check_due_after_a_round_written_by_hand_is_left_out_and_said(review: Review) -> None:
    review.record = _by_hand("critical (raised)", taken=review.hash())
    left_out = review("next")
    assert left_out["action"] == "align" and rid(1) in left_out["message"]


def test_a_check_written_by_hand_settles_its_round(review: Review) -> None:
    review.record = (
        _by_hand("critical", taken=GONE)
        + "\n## Check after round 1 (after the alignment check)\n\n"
        + f"The delta auditor, alone.\n\nstory_hash: {review.hash()}\n"
    )
    settled = review("next")
    assert settled["action"] == "align" and "message" not in settled


def test_a_check_that_was_made_is_not_said_to_be_missing(review: Review) -> None:
    """Its text is unknown: what cannot be told is whether a contract changed since."""
    review.record = _by_hand("critical", taken=GONE) + (
        f"\n## Check after round 1\n\nNo findings.\n\nstory_hash: {GONE}\n"
        f"\n## Alignment check\n\nNone.\n\nstory_hash: {review.hash()}\n"
    )
    said = review("next")
    assert said["action"] == "finalize"
    assert "since the check after round 1" in said["message"] and "No check was made" not in said["message"]


def test_an_unreadable_row_stops_the_script_with_its_line(review: Review) -> None:
    review.record = _by_hand(taken=review.hash()).replace(" | A \\| B | ", " | A | B | ")
    before = review.record
    for command in (["next"], ["keep"], ["round", "--reviewers", PLANNER]):
        code, answer = review.call(*command)
        assert code == 2
        line = next(n for n, text in enumerate(before.splitlines(), 1) if text.startswith(f"| {rid(1)}"))
        assert f"{RECORD}:{line}:" in answer["detail"]
    assert review.record == before
