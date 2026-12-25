"""Cross-checks between the prompts and the code they drive.

A prompt may be reworded freely; what it names must exist. Each test here
compares the prompts — the rendered agents, and the originals of the slash
commands — against the scripts, never against a sentence written in the
test; but for the rule of the tests, which the prompts must not contradict.
"""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, rendered_root, section

import review_ledger  # type: ignore[import-not-found]  # isort: skip
import targets  # type: ignore[import-not-found]  # isort: skip

IMPLEMENT_AGENTS = ("sph-implement-task", "sph-implement-setup-task")
VERIFIER = "sph-review-finding-verifier"

# A repository path written out in full. A placeholder (`<lane>`, `{{issue}}`)
# stops the match before its extension, so only concrete paths are checked.
_PATH_RE = re.compile(r"(?<![\w./-])((?:SPHarness|scripts|docs)/[\w./-]+\.(?:py|sh|md))(?!\.?\w)")
# A script call and the rest of its command, up to the end of the line or of the command — or up to a dash, after
# which a message says what else to run.
_CALL_RE = re.compile(r"SPHarness/scripts/(\w+)\.py((?:\\\n|[^\n`|;&)#—])*)")
_FLAG_RE = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
# The paths an implement agent commits: the one ``git add`` line of its step 4.
_STAGING_RE = re.compile(r"^git add (.*?) ':\(exclude\)", re.MULTILINE)


def unknown_flags(prompts: Mapping[str, str]) -> list[str]:
    """Each flag a prompt writes after ``SPHarness/scripts/<name>.py`` that the script does not define."""
    unknown = set()
    checked = 0
    for name, text in prompts.items():
        for script, rest in _CALL_RE.findall(text):
            path = HARNESS_SCRIPTS / f"{script}.py"
            if not path.is_file():
                continue  # reported by the tests of the paths
            source = path.read_text(encoding="utf-8")
            for flag in _FLAG_RE.findall(rest):
                checked += 1
                if f'"{flag}"' not in source:
                    unknown.add(f"{name}: {script}.py {flag}")
    assert checked, "no script call found: the scan is broken"
    return sorted(unknown)


def finish_handoffs(prompts: Mapping[str, str]) -> list[str]:
    """The prompts that hand off to finish-task with next_step.py."""
    return sorted(name for name, text in prompts.items() if re.search(r'--next-cmd\s+"?/?finish-task', text))


def asks_to_close(prompts: Mapping[str, str]) -> list[str]:
    """The prompts that ask whether to close the session."""
    return sorted(name for name, text in prompts.items() if re.search(r"close this session\?|keep it open", text, re.I))


def check_the_close(prompt: str) -> None:
    """The report, the shell reset, then the close when there is a command for it, never twice."""
    import finish_task  # type: ignore[import-not-found]

    text = collapsed(prompt)
    assert finish_task.SHELL_RESET in text
    done = text[text.index(finish_task.SHELL_RESET) + len(finish_task.SHELL_RESET) :]
    # A message sent while the finish ran is answered, and the session stays open for it.
    assert done.startswith(
        " Then, when `close_session` is `null`, stop. When the user wrote to this session while the finish ran, answer "
        "them, and stop: the session stays open. Otherwise run `close_session`, without asking."
    )
    for retry in ("run `close_session` again", "run it again, unchanged", "twice if the first Bash command"):
        assert retry not in text, retry


def agent_prompts() -> dict[str, str]:
    """Every rendered agent, by file name."""
    return {path.name: path.read_text(encoding="utf-8") for path in sorted(agents_dir().glob("*.md"))}


def commands() -> dict[str, str]:
    """The original of every slash command, by name."""
    paths = sorted((HARNESS_INSTALL / "commands").glob("sph-*.md"))
    assert paths, "no slash command found: the scan is broken"
    return {f"commands/{path.name}": path.read_text(encoding="utf-8") for path in paths}


def _named_paths() -> list[tuple[str, str]]:
    """Every path that an agent or a command names, with the prompt that names it."""
    prompts = {**agent_prompts(), **commands()}
    return sorted({(name, path) for name, text in prompts.items() for path in _PATH_RE.findall(text)})


def test_the_harness_paths_named_in_the_prompts_exist(harness_alone: Path) -> None:
    named = [(name, path) for name, path in _named_paths() if path.startswith("SPHarness/")]
    assert named, "no path found: the scan is broken"
    missing = [f"{name}: {path}" for name, path in named if not (harness_alone / path).exists()]
    assert not missing, "\n".join(missing)


def test_the_project_paths_named_in_the_prompts_have_a_fixed_place() -> None:
    """A page or a brick that ``check_project.py`` asks for, or that a project may go without."""
    import bricks  # type: ignore[import-not-found]
    import check_project  # type: ignore[import-not-found]

    places = {*targets.REQUIRED_PAGES, *targets.OPTIONAL_PAGES}
    places |= {f"{bricks.DIRECTORY}/{name}" for name in (bricks.VERIFY, *check_project.OPTIONAL_BRICKS)}
    named = [(name, path) for name, path in _named_paths() if not path.startswith("SPHarness/")]
    assert [path for _, path in named if path.startswith("docs/project/")], "no path found: the scan is broken"
    unknown = [f"{name}: {path}" for name, path in named if path not in places]
    assert not unknown, "\n".join(unknown)


def test_flags_the_agents_pass_to_the_scripts_exist() -> None:
    assert unknown_flags(agent_prompts()) == []


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_implement_agents_read_the_gate_without_a_pipe(stem: str) -> None:
    """A pipe hides the exit code: each gate step names the file that holds what the short answer leaves out."""
    import verify  # type: ignore[import-not-found]

    prompt = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    steps = {
        "quick": section(prompt, "### 2. Implement", "### 3. Quality gate"),
        "commit": section(prompt, "### 3. Quality gate", "### 4. Commit"),
    }
    for mode, step in steps.items():
        assert f"python SPHarness/scripts/verify.py --{mode}" in step
        assert f"`{verify.LOGS}/{mode}.log`" in collapsed(step)
        assert re.search(r"never pipe", collapsed(step), re.IGNORECASE)
    assert [line for line in prompt.splitlines() if re.search(r"verify\.py[^`]*\|", line)] == []


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_implement_agents_name_every_action_of_the_review_loop(stem: str) -> None:
    """Whatever ``review_ledger.py next-round`` can answer, the agent that runs the loop knows. The ledger answers
    ``fix-then-finish`` only in a factory lane: the factory agent alone knows it."""
    source = inspect.getsource(review_ledger._next_action)
    actions = set(re.findall(r'return out\("([a-z-]+)"', source))
    assert actions, "no action found: the scan is broken"
    assert "factory = _factory(data)" in source
    factory_only = source[source.index("    if factory:\n") : source.index("    elif n >= limit:")]
    assert source.count('out("fix-then-finish"') == factory_only.count('out("fix-then-finish"') == 1
    expected = actions - ({"fix-then-finish"} if stem == "sph-implement-task" else set())
    text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    assert not {action for action in expected if f"`{action}`" not in text}
    assert ("`fix-then-finish`" in text) is (stem != "sph-implement-task")


def test_verifier_example_is_accepted_by_the_ledger() -> None:
    """The JSON object the verifier is told to copy passes ``review_ledger.py add``'s validation."""
    text = (agents_dir() / f"{VERIFIER}.md").read_text(encoding="utf-8")
    example = re.search(r"^```json\n(.*?)\n^```$", text, re.DOTALL | re.MULTILINE)
    assert example, "the verifier prompt has no JSON example"
    obj = json.loads(example.group(1))
    snapshot = {check["ref"]: {"state": "accepted"} for check in obj["checks"]}
    review_ledger._validate(obj, snapshot, [finding["key"] for finding in obj["findings"]])


def test_every_rostered_reviewer_is_a_rendered_agent() -> None:
    stems = {
        stem
        for bug in (False, True)
        for mode in ("full", "delta")
        for n in (1, 2, 3)
        for stem in review_ledger._roster(bug, mode, n)
    }
    assert stems, "no reviewer found: the scan is broken"
    assert not sorted(stem for stem in stems if not (agents_dir() / f"{stem}.md").is_file())


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_implement_agents_pass_create_pr_only_the_flags_it_accepts(stem: str) -> None:
    """Every flag the agent passes to ``create_pr.py`` is one of its parser's."""
    import create_pr  # type: ignore[import-not-found]

    accepted = {opt for action in create_pr.build_parser()._actions for opt in action.option_strings}
    text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    calls = [rest for script, rest in _CALL_RE.findall(text) if script == "create_pr"]
    assert calls, "no create_pr.py call found: the scan is broken"
    passed = {flag for rest in calls for flag in _FLAG_RE.findall(rest)}
    assert passed and not sorted(passed - accepted)


def test_verifier_names_every_scenario_exempt_reviewer() -> None:
    """Step 3 of the verifier (grading) names every reviewer ``add`` lets go without a scenario."""
    text = (agents_dir() / f"{VERIFIER}.md").read_text(encoding="utf-8")
    grade = section(text, "3. **Grade.**", "4. **Decisions")
    assert not sorted(name for name in review_ledger.SCENARIO_EXEMPT if f"`{name}`" not in grade)


def test_the_helper_names_every_scenario_exempt_reviewer() -> None:
    """The merge gives an entry the exempt reviewer's name as ``source``."""
    merge = section((agents_dir() / "sph-review-runner.md").read_text(encoding="utf-8"), "## 2. Merge", "## Output")
    assert not sorted(name for name in review_ledger.SCENARIO_EXEMPT if f"`{name}`" not in merge)


def test_the_helpers_answer_is_what_consolidate_reads() -> None:
    """The keys and the severities of its example."""
    output = (agents_dir() / "sph-review-runner.md").read_text(encoding="utf-8").partition("## Output")[2]
    [entry] = json.loads(output.partition("```json\n")[2].partition("\n```")[0])
    assert set(entry) == {*review_ledger._CONSOLIDATED_KEYS, "body"} - {"key"}
    assert set(review_ledger.SEVERITIES) == set(re.findall(r"[a-z]+(?:-[a-z]+)+", entry["severity"]))


def test_verifier_judges_every_evidence_line_of_the_fit_auditor() -> None:
    """Every evidence line the fit auditor may write has its row in step 2 of the verifier."""
    fit = (agents_dir() / "sph-review-fit-auditor.md").read_text(encoding="utf-8")
    labels = re.findall(r"^\| `([A-Z][a-z]+(?: [a-z]+)?):", fit, re.MULTILINE)
    assert len(labels) == 6, labels
    text = (agents_dir() / f"{VERIFIER}.md").read_text(encoding="utf-8")
    verdicts = section(text, "2. **Verdicts.**", "3. **Grade.**")
    assert not [label for label in labels if f"`{label}:`" not in verdicts]


def test_the_setup_asks_nothing_for_an_epic() -> None:
    """An epic has no lane to propose: the setup runs at once, and its stop, which has no ``answers``, is printed."""
    text = (agents_dir() / "sph-setup-task.md").read_text(encoding="utf-8")
    proposal = collapsed(section(text, "## 1. Work out the proposal", "## 2. Ask once"))
    assert f"the label `{targets.EPIC_LABEL}` is an epic, which has no lane: ask nothing, skip step 2" in proposal
    assert "**Exit 3 without `answers`** (an epic," in collapsed(text)


PLANNERS = ("sph-create-plan", "sph-diagnose-task")
FINISH_OFFERERS = (*IMPLEMENT_AGENTS, "sph-diagnose-task", "sph-update-harness")


def test_the_planners_can_launch_the_implement_phase() -> None:
    """FINALIZE calls next_step.py with --launch, without asking; the user may opt out."""
    from launchers.phases import PHASE_WORD  # type: ignore[import-not-found]

    for stem in PLANNERS:
        text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
        calls = [rest for script, rest in _CALL_RE.findall(text) if script == "next_step"]
        assert calls, stem
        assert all("--launch" in _FLAG_RE.findall(rest) for rest in calls), stem
        assert f"Start the {PHASE_WORD['implement-task']} session?" not in text, stem
        handoff = " ".join(text[text.index("### Commit and hand off") :].split())
        assert "start the next phase" in handoff, stem


def test_the_finish_is_offered_not_handed_off() -> None:
    """No agent hands off to finish-task with next_step.py; the finish runs as a sub-agent."""
    prompts = agent_prompts()
    assert finish_handoffs(prompts) == []
    for stem in FINISH_OFFERERS:
        text = prompts[f"{stem}.md"]
        assert "Finish the task?" in text, stem
        assert "`sph-finish-task`" in text, stem
        assert "SPHarness/scripts/finish_task.py" in text, stem


def test_no_agent_asks_to_close_the_session() -> None:
    """The question has one sensible answer; the session closes itself, or stays open."""
    assert asks_to_close(agent_prompts()) == []


@pytest.mark.parametrize("stem", FINISH_OFFERERS)
def test_the_session_resets_its_shell_then_closes_itself(stem: str) -> None:
    """The report, the shell reset, then the close."""
    check_the_close(agent_prompts()[f"{stem}.md"])


def test_the_finish_agent_never_closes_a_session() -> None:
    """A sub-agent leaves the reset and the close to the session that spawned it; run by hand, it
    resets its shell and stops."""
    import finish_task  # type: ignore[import-not-found]

    raw = agent_prompts()["sph-finish-task.md"]
    sub_agent = collapsed(section(raw, "## Run as a sub-agent", "## The loop"))
    assert "however you were spawned" in sub_agent
    assert "never run the shell reset nor `close_session`" in sub_agent
    assert finish_task.SHELL_RESET not in sub_agent
    loop = collapsed(section(raw, "## The loop", "## Merge anyway"))
    assert f"{finish_task.SHELL_RESET} Then stop: you never run `close_session`" in loop


@pytest.mark.parametrize("stem", FINISH_OFFERERS)
def test_the_finish_statuses_are_known_to_its_callers(stem: str) -> None:
    """Every status finish_task.py ends a sub-agent's run on is acted on by the caller."""
    import finish_task  # type: ignore[import-not-found]

    final = set(finish_task.EXIT_CODES) - {"waiting"}
    assert final == {"done", "question", "blocked", "error"}
    text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    # `done` and `error` in the prompt — and `blocked` for the move of the harness, which fixes nothing itself; the
    # rest in the page that the prompt names with their case (`SPHarness/tests/docs/test_on_demand_docs.py`).
    in_prompt = ("done", "error", "blocked") if stem == "sph-update-harness" else ("done", "error")
    for status in in_prompt:
        assert f"- **`{status}`**" in text, (stem, status)
    assert "`close_session`" in text, stem
    in_page = " or ".join(f"`{status}`" for status in sorted(final - set(in_prompt)))
    assert (
        f'When the `status` is {in_page}, read `SPHarness/docs/implement-cases.md`, "A finish that is blocked or asks"'
    ) in collapsed(text), stem
    # The spawn prompt is the command alone: the rest is the finish agent's own "Run as a sub-agent".
    offer = collapsed(text[text.index("**The finish runs as a sub-agent.**") :])
    assert "the prompt `Run the finish of this task: <command>`" in offer, stem
    for gone in ("300000", "Stop at the first", "fenced `json` block", "Never ask the user"):
        assert gone not in offer, (stem, gone)


def test_the_finish_states_its_answer_format() -> None:
    """sph-finish-task, run as a sub-agent, ends with the JSON object in one fenced block."""
    text = (agents_dir() / "sph-finish-task.md").read_text(encoding="utf-8")
    assert "## Run as a sub-agent" in text
    assert "fenced `json` block" in text
    assert "Never\nask the user" in text or "Never ask the user" in text


def test_no_agent_asks_for_a_test_only_to_cover_a_line() -> None:
    """The rule of the tests (``SPHarness/docs/rules.md``, "Tests"): a line that no real use reaches is the user's
    decision, never a test written only to cover it. No agent asks for every changed line covered; the product
    implementer, who meets such a line, says so."""
    prompts = {name: collapsed(text) for name, text in agent_prompts().items()}
    coverage = re.compile(r"100 ?% on changed lines|cover every [\w ]*line you changed", re.IGNORECASE)
    assert [name for name, text in prompts.items() if coverage.search(text)] == []
    rule = collapsed(section((HARNESS_DOCS / "rules.md").read_text(encoding="utf-8"), "## Tests", "## "))
    assert "never a test written only to cover it" in rule
    assert re.search(
        r"no real use reaches gets no test written only to cover it.*?`# pragma: no cover`.*?the user's decision",
        prompts["sph-implement-task.md"],
    )


def _staged_paths(stem: str) -> list[str]:
    """The paths of the one ``git add`` line of an implement agent."""
    text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
    lines = _STAGING_RE.findall(text)
    assert len(lines) == 1, f"{stem}: expected one staging line, found {lines}"
    return lines[0].split()


def test_the_product_implement_agent_stages_every_product_tree() -> None:
    """The product agent stages product or neutral paths, and the product's docs, which every project
    has; the trees of the setting ``paths`` are staged in ``test_chain.py``."""
    staged = _staged_paths("sph-implement-task")
    classes = targets.Classes(rendered_root())
    assert not [path for path in staged if classes.classify(path) not in ("product", "neutral")]
    assert targets.CODE_DOCS_ROOT.rstrip("/") in staged


def test_the_product_implement_agent_may_edit_what_it_stages() -> None:
    """Every product tree the product agent stages is in its edit scope."""
    text = (agents_dir() / "sph-implement-task.md").read_text(encoding="utf-8")
    scope = section(text, "**Edit scope.**", "**Docs.**")
    classes = targets.Classes(rendered_root())
    staged = [path for path in _staged_paths("sph-implement-task") if classes.classify(path) == "product"]
    assert staged, "no product path staged: the scan is broken"
    assert not [path for path in staged if f"`{path}`" not in scope and f"`{path}/`" not in scope]


def test_the_factory_implement_agent_keeps_docs() -> None:
    """The factory agent still stages ``docs/`` and still may edit it."""
    assert "docs/" in _staged_paths("sph-implement-setup-task")
    text = (agents_dir() / "sph-implement-setup-task.md").read_text(encoding="utf-8")
    assert "`docs/`" in section(text, "**Edit scope.**", "**Discoveries.**")


def test_the_setup_agent_passes_the_base_through() -> None:
    """``--base`` reaches the script, and the one question names the base."""
    text = (agents_dir() / "sph-setup-task.md").read_text(encoding="utf-8")
    calls = [rest for script, rest in _CALL_RE.findall(text) if script == "setup_task"]
    assert any("--base" in _FLAG_RE.findall(rest) for rest in calls)
    assert "on base `<base>`" in section(text, "## 2. Ask once", "## 3. Run the setup")


def test_fix_then_finish_never_opens_a_round() -> None:
    """A factory task's last fix that leaves no commit goes straight to ``cap --decision fixed``:
    ``start-round`` would refuse the round ``--fixed-no-commit`` asks for. The command names the fixes, without which
    ``cap`` refuses it. Only the factory agent gets it."""
    text = collapsed((agents_dir() / "sph-implement-setup-task.md").read_text(encoding="utf-8"))
    finish = text[text.index("Action `fix-then-finish`") :]
    finish, _, names = finish.partition("--decision fixed")
    assert "no commit" in finish and "`--fixed-no-commit`" in finish
    assert names.startswith(" --fixed <F-x,F-y>`")


# --- the slash commands -----------------------------------------------------


def test_flags_the_commands_pass_to_the_scripts_exist() -> None:
    assert unknown_flags(commands()) == []


def test_no_command_hands_off_the_finish() -> None:
    """The finish runs as a sub-agent."""
    assert finish_handoffs(commands()) == []


def test_no_command_asks_to_close_the_session() -> None:
    """The question has one sensible answer; the session closes itself, or stays open."""
    assert asks_to_close(commands()) == []


def test_the_finish_command_resets_its_shell_then_closes_the_session() -> None:
    """The command closes as the implement agents do."""
    check_the_close(commands()["commands/sph-finish-task.md"])


def test_the_finish_command_shows_no_raw_json() -> None:
    """The command keeps its one shot: each other status is printed as text, then it stops."""
    text = collapsed(commands()["commands/sph-finish-task.md"])
    for fragment in (
        "never print the JSON itself",
        "`question`: print `question`, with the `run` command of each of the `answers`, and stop",
        "`blocked`: print what the sub-agent said above the block, then `message`, and stop",
        "`error`: print `message`, and stop",
    ):
        assert fragment in text, fragment


def test_the_cut_auditor_knows_the_cut_of_an_epic() -> None:
    """The session that writes an epic has its cut checked before an issue exists: no story, and its own questions."""
    text = collapsed((agents_dir() / "sph-plan-cut-auditor.md").read_text(encoding="utf-8"))
    given, asked = text.index("the cut of an **epic**"), text.index("- **The cut of an epic.**")
    assert "there is no story and no issue yet" in text[given:asked]
    in_order(
        text[asked:],
        [
            "when one task holds the whole",
            "does it ship alone, in its one lane?",
            "does a task need code that only a later one brings?",
            "change the same files?",
            "do the tasks reach the goal",
            "another cut of an epic",
        ],
    )


def test_the_cut_auditor_audits_a_task_that_becomes_an_epic() -> None:
    """A plan has the cut of its task checked before it asks "make it an epic?": the criterion of ``epics.md``, the
    task's own part, the other tasks, and the issues that waited for the task."""
    text = collapsed((agents_dir() / "sph-plan-cut-auditor.md").read_text(encoding="utf-8"))
    assert "split" not in text.lower()
    assert "sli" + "ce" not in text.lower()
    given = text.index("a task that **becomes an epic**")
    assert '`SPHarness/docs/epics.md`, "A task that proves too large"' in text[given:]
    asked = text.index("- **A task that becomes an epic.**")
    in_order(
        text[asked:],
        [
            "the criterion",
            "the task's own part",
            "stay in the task's own target",
            "each other task",
            "a new task that needs an open task of the epic",
            "the hand-over",
            "the task of the epic that it really needs",
        ],
    )
    too_large = text.index("- **Is the task too large?**")
    assert "keep as one task" in text[too_large:asked]


@pytest.mark.parametrize("labels", [["kind:feature", "target:product"], ["kind:bug", "target:factory"], None])
@pytest.mark.parametrize("stem", ["sph-implement-task", "sph-implement-setup-task"])
def test_the_implement_agents_cut_no_story(stem: str, labels: list[str] | None) -> None:
    """Wider work found during the implementation is written down as discoveries: no story is cut there."""
    from SPHarness.tests.agents._rendered import agents_for

    text = collapsed((agents_for(labels) / f"{stem}.md").read_text(encoding="utf-8"))
    assert "**Split.**" not in text
    assert "split" not in text.lower()
    assert "is not cut here: what is left is written down as discoveries" in text
    assert "is a *discovery*" in text
