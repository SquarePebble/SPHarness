"""Cross-checks between the prompts and the code they drive.

A prompt may be reworded freely; what it names must exist. Each test here
compares the prompts — the rendered agents, the steps that a script prints
for one of them, and the originals of the slash commands — against the scripts, never against a sentence written in the
test.
"""

from __future__ import annotations

import inspect
import json
import re
from collections.abc import Mapping
from pathlib import Path

import pytest

from SPHarness.tests._paths import HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests.agents._rendered import agents_dir, collapsed, in_order, move_steps, rendered_root, section

import targets  # type: ignore[import-not-found]  # isort: skip
from review_loop import findings, next_action, rounds, verdicts  # type: ignore[import-not-found]  # isort: skip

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


# The steps of a session whose worktree the finish removed, by what each names: the line of the report, the command that
# resets the shell, the key that closes the session.
SHELL_RESET = ["`Worktree removed: …`", "`true`"]
THE_CLOSE = [*SHELL_RESET, "`close_session`"]


# The steps of a move of the harness, by the name of their template: the rest of the prompt of ``sph-update-harness``.
MOVE_STEPS = "_move_steps"


def agent_prompts() -> dict[str, str]:
    """Every rendered agent, by file name, and the steps of a move."""
    agents = {path.name: path.read_text(encoding="utf-8") for path in sorted(agents_dir().glob("*.md"))}
    return {**agents, f"{MOVE_STEPS}.md": move_steps()}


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
        assert f"SPHarness/sph SPHarness/scripts/verify.py --{mode}" in step
        assert f"`{verify.LOGS}/{mode}.log`" in collapsed(step)
    assert [line for line in prompt.splitlines() if re.search(r"verify\.py[^`]*\|", line)] == []


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_implement_agents_name_every_action_of_the_review_loop(stem: str) -> None:
    """Whatever ``review_ledger.py next-round`` can answer, the agent that runs the loop knows. The ledger answers
    ``fix-then-finish`` only in a factory lane: the factory agent alone knows it."""
    source = inspect.getsource(next_action._next_action)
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
    verdicts._validate(obj, snapshot, [finding["key"] for finding in obj["findings"]])


def test_every_rostered_reviewer_is_a_rendered_agent() -> None:
    stems = {
        stem
        for bug in (False, True)
        for mode in ("full", "delta")
        for n in (1, 2, 3)
        for stem in rounds._roster(bug, mode, n)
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
    assert not sorted(name for name in verdicts.SCENARIO_EXEMPT if f"`{name}`" not in grade)


def test_the_helper_names_every_scenario_exempt_reviewer() -> None:
    """The merge gives an entry the exempt reviewer's name as ``source``."""
    merge = section((agents_dir() / "sph-review-runner.md").read_text(encoding="utf-8"), "## 2. Merge", "## Output")
    assert not sorted(name for name in verdicts.SCENARIO_EXEMPT if f"`{name}`" not in merge)


def test_the_helpers_answer_is_what_consolidate_reads() -> None:
    """The keys and the severities of its example."""
    output = (agents_dir() / "sph-review-runner.md").read_text(encoding="utf-8").partition("## Output")[2]
    [entry] = json.loads(output.partition("```json\n")[2].partition("\n```")[0])
    assert set(entry) == {*verdicts._CONSOLIDATED_KEYS, "body"} - {"key"}
    assert set(findings.SEVERITIES) == set(re.findall(r"[a-z]+(?:-[a-z]+)+", entry["severity"]))


def test_verifier_judges_every_evidence_line_of_the_fit_auditor() -> None:
    """Every evidence line the fit auditor may write has its row in step 2 of the verifier."""
    fit = (agents_dir() / "sph-review-fit-auditor.md").read_text(encoding="utf-8")
    labels = re.findall(r"^\| `([A-Z][a-z]+(?: [a-z]+)?):", fit, re.MULTILINE)
    assert len(labels) == 6, labels
    text = (agents_dir() / f"{VERIFIER}.md").read_text(encoding="utf-8")
    verdicts = section(text, "2. **Verdicts.**", "3. **Grade.**")
    assert not [label for label in labels if f"`{label}:`" not in verdicts]


def test_the_setup_knows_an_epic() -> None:
    """By its label, before the one question; its stop has no ``answers``."""
    text = (agents_dir() / "sph-setup-task.md").read_text(encoding="utf-8")
    assert f"`{targets.EPIC_LABEL}`" in section(text, "## 1. Work out the proposal", "## 2. Ask once")
    assert "**Exit 3 without `answers`**" in text


PLANNERS = ("sph-create-plan", "sph-diagnose-task")
FINISH_OFFERERS = (*IMPLEMENT_AGENTS, MOVE_STEPS)
ABANDON_COMMAND = ".claude/commands/sph-abandon-task.md"


def test_the_planners_can_launch_the_implement_phase() -> None:
    """FINALIZE calls next_step.py with --launch."""
    for stem in PLANNERS:
        text = (agents_dir() / f"{stem}.md").read_text(encoding="utf-8")
        calls = [rest for script, rest in _CALL_RE.findall(text) if script == "next_step"]
        assert calls, stem
        assert all("--launch" in _FLAG_RE.findall(rest) for rest in calls), stem


def test_the_finish_is_offered_not_handed_off() -> None:
    """No agent hands off to finish-task with next_step.py; the finish runs as a sub-agent."""
    prompts = agent_prompts()
    assert finish_handoffs(prompts) == []
    for stem in FINISH_OFFERERS:
        text = prompts[f"{stem}.md"]
        assert "Finish the task?" in text, stem
        assert "`sph-finish-task`" in text, stem
        assert "SPHarness/scripts/finish_task.py" in text, stem


@pytest.mark.parametrize("stem", FINISH_OFFERERS)
def test_the_session_resets_its_shell_then_closes_itself(stem: str) -> None:
    """The report, the shell reset, then the close."""
    in_order(collapsed(agent_prompts()[f"{stem}.md"]), THE_CLOSE)


def test_the_finish_agent_resets_its_shell_in_its_own_session_only() -> None:
    """Run as a sub-agent, it leaves the reset to the session that spawned it."""
    raw = agent_prompts()["sph-finish-task.md"]
    in_order(collapsed(section(raw, "## The loop", "## Merge anyway")), SHELL_RESET)
    sub_agent = collapsed(section(raw, "## Run as a sub-agent", "## The loop"))
    assert not [step for step in SHELL_RESET if step in sub_agent]


@pytest.mark.parametrize("stem", FINISH_OFFERERS)
def test_the_finish_statuses_are_known_to_its_callers(stem: str) -> None:
    """Every status finish_task.py ends a sub-agent's run on is acted on by the caller: in its prompt, or in the
    section that the prompt names with that status."""
    import finish_task  # type: ignore[import-not-found]

    final = set(finish_task.EXIT_CODES) - {"waiting"}
    assert final == {"done", "question", "blocked", "error"}
    text = agent_prompts()[f"{stem}.md"]
    offer = collapsed(text[text.index("**The finish runs as a sub-agent.**") :])
    page = (HARNESS_DOCS / "implement-cases.md").read_text(encoding="utf-8")
    title = "## A finish that is blocked or asks"
    assert "`close_session`" in offer
    known = {status for status in final if f"- **`{status}`**" in offer}
    assert {"done", "error"} <= known
    assert f'`SPHarness/docs/implement-cases.md`, "{title.removeprefix("## ")}"' in offer
    for status in final - known:
        assert f"`{status}`" in offer, status
        assert f"- **`{status}`**" in page[page.index(title) :], status


def test_a_diagnosis_with_no_fix_abandons_its_task() -> None:
    """By the command's file, whose question is the only one: the finish would refuse."""
    text = agent_prompts()["sph-diagnose-task.md"]
    [end] = [part for part in text.split("\n\n") if part.startswith("**Exits 2 and 3, no fix.**")]
    assert ABANDON_COMMAND in end and "`--keep-issue`" in end
    assert "SPHarness/scripts/finish_task.py" not in text


@pytest.mark.parametrize("stem", IMPLEMENT_AGENTS)
def test_an_implement_agent_asked_to_abandon_follows_the_command(stem: str) -> None:
    text = agent_prompts()[f"{stem}.md"]
    assert ABANDON_COMMAND in text[text.index("**Abandoning the task.**") :]


def test_a_move_is_abandoned_on_every_status() -> None:
    """In its own steps: the version in place may not have the command."""
    steps = section(agent_prompts()[f"{MOVE_STEPS}.md"], "**Abandoning the move.**", "## 1. Move")
    assert "SPHarness/scripts/abandon_task.py" in steps
    for status in ("question", "done", "blocked", "error"):
        assert f"\n- `{status}` — " in steps, status


def test_the_finish_states_its_answer_format() -> None:
    """sph-finish-task, run as a sub-agent, ends with the JSON object in one fenced block."""
    text = (agents_dir() / "sph-finish-task.md").read_text(encoding="utf-8")
    assert "`json`" in section(text, "## Run as a sub-agent", "## The loop")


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
    assert "`<base>`" in section(text, "## 2. Ask once", "## 3. Run the setup")


def test_fix_then_finish_never_opens_a_round() -> None:
    """A factory task's last fix that leaves no commit goes straight to ``cap --decision fixed``:
    ``start-round`` would refuse the round ``--fixed-no-commit`` asks for. The command names the fixes, without which
    ``cap`` refuses it. Only the factory agent gets it."""
    text = collapsed((agents_dir() / "sph-implement-setup-task.md").read_text(encoding="utf-8"))
    finish = text[text.index("Action `fix-then-finish`") :]
    assert "review_ledger.py cap --issue <N> --decision fixed --fixed <F-x,F-y>`" in finish


# --- the slash commands -----------------------------------------------------


def test_flags_the_commands_pass_to_the_scripts_exist() -> None:
    assert unknown_flags(commands()) == []


def test_the_command_of_the_principles_declares_a_lane_and_cites_a_step_that_exists() -> None:
    """Its labels are the lane, which nobody is asked; the answer of the setup is read as the setup agent reads it."""
    text = commands()["commands/sph-principles.md"]
    [labels] = re.findall(r'--labels "([^"]+)"', text)
    assert targets.parse_axes(labels.split(","))["lane"] == "feature-product"
    step = "4. Read the result"
    assert f'`.claude/agents/sph-setup-task.md`, "{step}"' in collapsed(text)
    assert f"\n## {step}\n" in (agents_dir() / "sph-setup-task.md").read_text(encoding="utf-8")


def test_the_command_of_a_harness_issue_files_there_with_a_lane() -> None:
    """In the repository that the projects take the harness from, with the labels that its setup reads as the lane."""
    import adopt  # type: ignore[import-not-found]

    text = commands()["commands/sph-harness-issue.md"]
    repository = adopt.URL.removeprefix("https://github.com/").removesuffix(".git")
    named = re.findall(r"(?:github\.com|repos)/([\w-]+/[\w-]+)", text)
    assert f"repos/{repository}/issues" in text
    assert set(named) == {repository}
    labels = re.findall(r"-f 'labels\[\]=([^']+)'", text)
    for kind in ("bug", "feature"):
        assert f"`kind:{kind}`" in text
        declared = [label.replace("<kind>", kind) for label in labels]
        assert targets.parse_axes(declared)["lane"] == f"{kind}-product"


def test_no_command_hands_off_the_finish() -> None:
    """The finish runs as a sub-agent."""
    assert finish_handoffs(commands()) == []


def test_the_finish_command_resets_its_shell_then_closes_the_session() -> None:
    """The command closes as the implement agents do."""
    in_order(collapsed(commands()["commands/sph-finish-task.md"]), THE_CLOSE)


def test_the_abandon_command_acts_on_every_status_and_closes_the_session() -> None:
    import finish_task  # type: ignore[import-not-found]

    text = commands()["commands/sph-abandon-task.md"]
    assert "SPHarness/scripts/abandon_task.py" in text
    for status in set(finish_task.EXIT_CODES) - {"waiting"}:
        assert f"\n- `{status}`: " in text, status
    in_order(collapsed(text), THE_CLOSE)


def test_the_finish_command_acts_on_every_status() -> None:
    import finish_task  # type: ignore[import-not-found]

    text = commands()["commands/sph-finish-task.md"]
    for status in set(finish_task.EXIT_CODES) - {"waiting"}:
        assert f"\n- `{status}`: " in text, status
