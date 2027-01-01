"""What the harness writes for one machine is gitignored — narrowly.

The patterns are read in the original of the harness's block of
`.gitignore`, `SPHarness/install/gitignore`; `check_project.py` says when git
ignores a file that a project must commit.

The launcher writes the per-worktree GUI phase pin into
`<worktree>/.claude/settings.local.json` (see
`SPHarness/scripts/launchers/pin.py::_write_phase_agent`). That file is
per-developer and must never be committed. The agent files
(`.claude/agents/sph-*.md`) are rendered per
worktree and gitignored too — the templates under
`SPHarness/scripts/agent_templates/` are the tracked source of truth. What
stays tracked is `.claude/commands/` and `.claude/settings.json`.

It is deliberately **not** described as machine-written: Claude Code
persists the user's own `permissions` decisions there, which is exactly why
the writer refuses to rewrite a file it cannot parse. "Machine-written" was
the premise that justified the deleted rebuild path.

These assertions read the patterns **as text** rather than calling
`git check-ignore`: `check-ignore` also consults the user's global
excludes (`~/.config/git/ignore`), where the pattern happens to be
present on the author's machine, so a `check-ignore`
based test would pass spuriously on a repo that never gained the entry.

The pattern carries a trailing `*` so it also covers
the writer's **siblings** — the atomic-write temp
(`settings.local.json.<random>.tmp`). `finally` cleanup covers Ctrl-C and
`SystemExit` but not `SIGKILL`, an OOM kill, or power loss, so a temp can
survive; un-ignored it would be swept into the next commit by a
`git add .claude/` and would
make `sph-finish-task` prompt "Force-delete and lose this work?" over a
stray temp file.
"""

from __future__ import annotations

import fnmatch

import pytest

from SPHarness.tests._paths import HARNESS_DIR, HARNESS_INSTALL

GITIGNORE = HARNESS_INSTALL / "gitignore"

# Filenames the patterns must cover: each file that the harness writes there, and the temporary sibling that a killed
# write leaves.
COVERED_FILENAMES = (
    ".claude/settings.local.json",
    ".claude/settings.local.json.k3x9_a1b.tmp",
    ".lane_check_cache",
    ".lane_check_cache.k3x9_a1b.tmp",
)


def _patterns() -> list[str]:
    """Return stripped, non-comment, non-empty lines of `.gitignore`."""
    lines = GITIGNORE.read_text(encoding="utf-8").splitlines()
    return [stripped for stripped in (line.strip() for line in lines) if stripped and not stripped.startswith("#")]


@pytest.mark.parametrize("filename", COVERED_FILENAMES)
def test_gitignore_pattern_covers_the_writer_siblings(filename: str) -> None:
    """Each file that a write can leave behind is matched by some pattern.

    Matched with `fnmatch` against the patterns read from `.gitignore`.
    `fnmatch` is not a gitignore engine (its `*` crosses `/`), which is
    harmless for a literal path carrying a single trailing `*`.
    """
    matching = [p for p in _patterns() if fnmatch.fnmatch(filename, p)]
    assert matching, (
        f"{filename!r} is matched by no .gitignore pattern — what a killed write leaves (the atomic-write temp) would "
        f"be offered for commit, then swept into the next one by a `git add`."
    )


def test_gitignore_ignores_rendered_agent_files() -> None:
    """The agent files are rendered per worktree and never offered for commit; a project's own agents are."""
    assert ".claude/agents/sph-*.md" in _patterns()
    assert not [p for p in _patterns() if fnmatch.fnmatch(".claude/agents/reviewer.md", p)]


def test_gitignore_ignores_the_harness_coverage_data() -> None:
    """The measured run's data, under ``.sph/coverage/`` (``SPHarness/scripts/coverage.ini``), is never
    committed — a directory of its own, whatever names coverage gives its files."""
    assert ".sph/coverage/" in _patterns()


@pytest.mark.parametrize(
    "path", [".sph/venv*", ".sph/python", ".sph/review/", ".sph/explain/", ".sph/led/", ".sph/verify/"]
)
def test_what_the_harness_writes_is_ignored(path: str) -> None:
    """One machine's environment and its Python, review rounds, explanation pages, who leads a session and the gate's output."""
    assert path in _patterns()


def test_the_harness_ignores_what_the_tools_leave_inside_it() -> None:
    """Python's caches and the macOS Finder's file, in its own file: the project's does not reach inside a submodule, and
    a project may ignore neither. The one rule about the caches: the project's block has no second one."""
    assert (HARNESS_DIR / ".gitignore").read_text(encoding="utf-8").split() == ["__pycache__/", ".DS_Store"]
    assert [pattern for pattern in _patterns() if "__pycache__" in pattern] == []


def test_sph_local_settings_are_ignored() -> None:
    """The per-machine project settings are ignored, the tracked ones are not.

    Read as text, like the tests above: ``.sph/settings.json`` is tracked, so
    no pattern may cover it.
    """
    patterns = _patterns()
    assert ".sph/settings.local.json" in patterns
    assert not [p for p in patterns if fnmatch.fnmatch(".sph/settings.json", p)]
    assert not {".sph", ".sph/", ".sph/*", ".sph/*.json"} & set(patterns)
