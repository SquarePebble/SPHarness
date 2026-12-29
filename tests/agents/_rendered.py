"""Session-cached rendering of the agent files for the agent tests.

The agent files under ``.claude/agents/`` are gitignored, rendered
outputs: on a fresh clone with no render they do not exist, so the tests
must not read the working-tree copies. This helper renders the tracked
templates for the sample project and exposes the agents dir:
:func:`agents_dir` with no task bound, rendered once per worker, and
:func:`agents_for` for a task with given labels, rendered once per run. A
test reads them and never writes there.
"""

from __future__ import annotations

import atexit
import re
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from SPHarness.tests import _reads
from SPHarness.tests._paths import AGENT_TEMPLATES, HARNESS_SCRIPTS
from SPHarness.tests._sample import SAMPLE_NAMES, built_state, state_key, write_sample_pages

# ``render_agents`` is a top-level module under ``SPHarness/scripts/`` — put it on
# ``sys.path`` here (idempotent with the autouse fixture) so this module can
# import it at import time, before the fixture fires.
sys.path.insert(0, str(HARNESS_SCRIPTS))

import render_agents as _r  # type: ignore[import-not-found]  # noqa: E402
import update_harness  # type: ignore[import-not-found]  # noqa: E402

_cache: list[Path] = []


def _render_in(root: Path, **task: Any) -> None:
    """Every template rendered for the sample under ``root``, with ``task``, the task's arguments of the context."""
    write_sample_pages(root)
    ctx = _r.build_render_context(root, fetch=False, **task)
    _r.render_all(root, context=ctx, out_root=root, templates_dir=AGENT_TEMPLATES)


def rendered_root() -> Path:
    """Render all templates once into a cached temp dir; each test that takes it has read what the render read."""
    if not _cache:
        tmp = Path(tempfile.mkdtemp(prefix="sph_rendered_"))
        atexit.register(shutil.rmtree, tmp, ignore_errors=True)
        root = tmp / "root"
        root.mkdir()
        with _reads.kept(tmp / "reads"):
            _render_in(root, bound=False)
        _cache.append(root)
    _reads.give(_cache[0].parent / "reads")
    return _cache[0]


def agents_dir() -> Path:
    """Return the rendered ``.claude/agents`` dir."""
    return rendered_root() / ".claude" / "agents"


def move_steps(names: Any = SAMPLE_NAMES) -> str:
    """The steps of a move of the harness, which ``update_harness.py steps`` prints for its agent, no task bound."""
    script = f"{rendered_root().resolve()}/SPHarness/scripts/update_harness.py"
    return str(
        update_harness.render_steps(names, "<N>", "<worktree>", script, str(HARNESS_SCRIPTS / "abandon_task.py"))
    )


def agents_for(labels: list[str] | None) -> Path:
    """The ``.claude/agents`` dir rendered for the task 42, "A title", with these labels; ``None``: no task bound.

    A shared state (``built_state``) that is read and never copied: alone among them, it holds the path where it was
    built, as the task's worktree. That path is gone, so a test that reads it renders its own agents. The state's name
    is a hash, since the agents print it and some tests refuse a label in them.
    """
    if labels is None:
        return agents_dir()

    def build(work: Path) -> None:
        _render_in(work, bound=True, issue=42, title="A title", labels=labels)

    return built_state(f"rendered-{state_key(labels)}", build) / ".claude" / "agents"


def holders(text: str) -> dict[str, int]:
    """The rendered agents that hold ``text``, no task bound, each with how many times."""
    texts = {path.stem: path.read_text(encoding="utf-8") for path in agents_dir().glob("*.md")}
    return {stem: held.count(text) for stem, held in texts.items() if text in held}


def section(text: str, start: str, end: str) -> str:
    """The text from the line that starts with ``start`` up to the next line that starts with ``end``."""
    match = re.search(rf"^[ \t]*{re.escape(start)}.*?(?=^[ \t]*{re.escape(end)})", text, re.DOTALL | re.MULTILINE)
    assert match, f"section {start!r} … {end!r} not found"
    return match.group(0)


def plan_roster(planner: str) -> list[str]:
    """The reviewers that a planner, its prompt given, names in the command that opens a round."""
    [named] = re.findall(r"plan_review\.py round .*--reviewers (\S+)", section(planner, "## REVIEW", "## TRIAGE"))
    return str(named).split(",")


def collapsed(text: str) -> str:
    """The text on single spaces: the prompts wrap their lines."""
    return re.sub(r"\s+", " ", text)


def in_order(text: str, fragments: list[str]) -> None:
    """Each fragment occurs, its first occurrence after the first occurrence of the one before."""
    position = -1
    for fragment in fragments:
        found = text.find(fragment, position + 1)
        assert found > position, (fragment, text)
        position = found
