#!/usr/bin/env python3
"""Render the per-worktree agent files from Jinja templates.

One tracked template per agent lives under
``SPHarness/scripts/agent_templates/`` (``sph-<name>.md.j2``, plus the
leading-underscore partials ``_base``, ``_macros``, ``_planner`` and
``_implement``, ``.md.j2`` each, and ``_move_steps.md.j2``, the steps of a
move of the harness, which no agent includes: ``update_harness.py steps``
renders it when the move's agent asks for them). This
module renders the agents into the gitignored ``.claude/agents/`` with the
task's fixed facts (issue, branch, worktree, story path, lane) printed
into the orchestrators, so the model never substitutes them itself.

Public API:

- :func:`build_render_context` — resolve every render variable for a
  worktree (task-bound or task-agnostic); **always** returns every key.
- :func:`render_all` — render every template, writing atomically;
  returns the list of files written.
- :func:`render_text` — render one template with the variables given, and
  return its text.
- :func:`main` — the ``SPHarness/sph SPHarness/scripts/render_agents.py`` CLI.

Custom Jinja delimiters (``[[ ]]`` for variables, ``[% %]`` for blocks)
keep the runtime placeholders of the agent prose (``{{pr_number}}``,
``{{title}}``) inert with no ``{% raw %}`` pass. Comments keep Jinja's
default ``{# #}``.

The templates print a task value with ``[[ task_issue ]]``,
``[[ task_branch ]]``, ``[[ task_worktree ]]``, ``[[ task_story ]]``,
``[[ task_ref ]]``, ``[[ task_ledger ]]``, ``[[ task_review_record ]]`` and
``[[ task_review_dir ]]``:
the real value when a task is bound, a readable placeholder (``<N>``,
``<prefix>_<N>``, ``<worktree>``, ``docs/stories/<prefix>-<N>.story.md``) otherwise.
Every task name comes from ``task_names.py``; a template never writes the
prefix: it uses ``[[ project_prefix ]]`` and the ``*_form`` placeholders.
Nor does it write the base branch: ``[[ base_branch ]]`` is the
task's base — its issue's ``base:`` label, else the project's setting —
and ``[[ base_ref ]]`` its ``origin/<base>``. Nor does it write a product
path nor a factory one: ``[[ product_paths ]]`` and
``[[ factory_paths ]]`` are the setting ``paths`` of the worktree with the
harness's own places (the harness itself is product where the setting ships it), ``[[ product_staged ]]`` and ``[[ factory_staged ]]``
those that exist, which ``git add`` can name. It
names an optional page of the project only under a test on
``optional_pages``, the ones that exist.
The variables are listed in ``SPHarness/docs/agent-templates.md``.

The CLI exits 0 on success, 1 on a render error (``error: …`` on
stderr), and 2 when the project settings cannot give the prefix, the base or the paths (the JSON stop ``bad
project settings``, or ``directory not found`` for a ``--work-dir`` that does not exist, its line on stderr).

"""

from __future__ import annotations

import argparse
import contextlib
import os
import sys
from pathlib import Path

import context as context_mod  # type: ignore[import-not-found]
import harness_env  # type: ignore[import-not-found]
import models  # type: ignore[import-not-found]
import project_settings  # type: ignore[import-not-found]
import targets  # type: ignore[import-not-found]
import task_base  # type: ignore[import-not-found]
import task_names  # type: ignore[import-not-found]
from launchers.phases import (  # type: ignore[import-not-found]
    LANE_PHASES,
    PHASE_TO_AGENT,
    PHASE_WORD,
    first_phase,
    implement_phase,
)

from utils import atomic_write, run_git  # type: ignore[import-not-found]

# Run as a script on an interpreter without jinja2, re-run on the tree's harness interpreter, before the
# import. Imported as a module, the caller handles the ImportError.
if __name__ == "__main__":
    harness_env.warn_outside()
    harness_env.require("jinja2")

import jinja2  # noqa: E402 - after the re-run above, which must come first


class RenderError(RuntimeError):
    """Raised by :func:`render_all` when rendering cannot proceed.

    It wraps :class:`jinja2.TemplateError` and output ``OSError``, and says
    which required page of the project is missing. A missing ``jinja2``
    surfaces as ``ImportError`` at import time — which is why the hooks
    import this module function-locally.
    """


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

# Orchestrators are exactly the agents a phase maps to (single source of
# truth: ``launchers/phases.py`` — which imports nothing from here, so no
# cycle).
ORCHESTRATORS: frozenset[str] = frozenset(PHASE_TO_AGENT.values())

# The four orchestrators whose phase protocol varies by lane; they carry
# the ``lane_paragraph`` macro.
LANE_AWARE: frozenset[str] = frozenset(
    {
        "sph-create-plan",
        "sph-diagnose-task",
        "sph-implement-task",
        "sph-implement-setup-task",
    }
)

# The hidden reviewer / helper sub-agents. They get nothing extra —
# no Task facts, no Reference map — so their isolation
# contracts ("plan text only", "diff only") hold.
SUBAGENTS: frozenset[str] = frozenset(
    {
        "sph-plan-concrete-planner",
        "sph-plan-dev-proxy",
        "sph-plan-scope-guardian",
        "sph-plan-delta-auditor",
        "sph-plan-cut-auditor",
        "sph-diag-root-cause-skeptic",
        "sph-diag-fix-minimalist",
        "sph-review-edge-case-hunter",
        "sph-review-correctness-hunter",
        "sph-review-fit-auditor",
        "sph-review-acceptance-auditor",
        "sph-review-regression-proof",
        "sph-review-finding-verifier",
        "sph-review-runner",
    }
)

_AGENTS_DIR = Path(".claude") / "agents"


# ---------------------------------------------------------------------------
# Root resolution
# ---------------------------------------------------------------------------


def _default_templates_dir(work_dir: str) -> Path:
    """``work_dir``-first templates dir; fall back to this package's copy."""
    candidate = Path(work_dir) / "SPHarness" / "scripts" / "agent_templates"
    if candidate.is_dir():
        return candidate
    return Path(__file__).parent / "agent_templates"


def templates_for(work_dir: str | os.PathLike[str], stem: str) -> Path:
    """The templates that render the agent ``stem`` in ``work_dir``: the worktree's, else this package's when the
    worktree's version has no template for it — a task that moved its harness to a version older than its own phase.
    The worktree's render would remove the agent of the session that runs the task."""
    default = _default_templates_dir(str(work_dir))
    if (default / f"{stem}.md.j2").is_file():
        return default
    return Path(__file__).parent / "agent_templates"


# ---------------------------------------------------------------------------
# Render context
# ---------------------------------------------------------------------------


def _current_branch(work_dir: str) -> str | None:
    """The worktree's current branch, or ``None`` when git fails.

    Uses the renderer's own ``git -C`` call (``check=False``);
    ``utils.get_current_branch()`` takes no ``cwd`` and raises.
    """
    result = run_git(["-C", work_dir, "branch", "--show-current"], check=False)
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def _fetch_fields(issue: int) -> tuple[dict, bool]:
    """Return ``(fields, ok)`` — ``ok`` is ``False`` on any lookup failure.

    ``fetch_issue_fields`` already degrades a non-zero exit / unparseable
    JSON to the empty sentinel; a missing ``gh`` binary raises
    ``FileNotFoundError`` (an ``OSError``), which we catch here.
    """
    try:
        fields = context_mod.fetch_issue_fields(issue)
    except OSError:
        return {}, False
    if not fields.get("title") and not fields.get("labels"):
        return fields, False
    return fields, True


def build_render_context(
    work_dir: str | os.PathLike[str],
    *,
    bound: bool | None = None,
    issue: int | None = None,
    title: str | None = None,
    labels: list[str] | None = None,
    fetch: bool = True,
    names: task_names.TaskNames | None = None,
    setting: str | None = None,
) -> dict:
    """Resolve every render variable for ``work_dir``.

    Always returns every key (``None`` where unresolved). ``bound=None``
    derives task-boundness from the branch; ``bound=False`` forces the
    task-agnostic render (the tests use it whatever branch they run on);
    ``bound=True`` forces the task-bound render.

    Every task name — the issue read from the branch included — comes from
    ``names``; ``None`` means the names of ``work_dir``'s project,
    ``task_names.names(work_dir)``. A ``project_settings.SettingsError`` it
    raises is raised as :class:`RenderError`, with the same message.

    ``base_branch`` is the bound task's base, read from ``labels``
    (``task_base.of_task``), and the project's default base ``setting``
    when the render is unbound or the labels are not known; ``setting=None``
    means the setting of ``work_dir``'s main checkout. The paths are the
    setting ``paths`` of ``work_dir`` itself. A
    ``project_settings.SettingsError`` or ``task_base.TaskBaseError`` is
    raised as :class:`RenderError`.

    The ``task_*`` keys are what the templates print: the bound task's
    value, or a readable placeholder when no task is bound.
    """
    work_dir = str(work_dir)
    try:
        if names is None:
            names = task_names.names(work_dir)
        if setting is None:
            setting = task_base.setting(project_settings.main_checkout_of(work_dir), names)
        paths = targets.paths(work_dir)
    except project_settings.SettingsError as exc:
        raise RenderError(str(exc)) from exc
    branch = _current_branch(work_dir)

    if issue is None and bound is not False:
        issue = names.issue_from_branch(branch) if branch else None
    if bound is False:
        issue = None

    bound_task = issue is not None and issue > 0

    facts_state = "unbound"
    if bound_task:
        facts_state = "bound"
        if title is None and labels is None and fetch:
            fields, ok = _fetch_fields(issue)  # type: ignore[arg-type]
            if ok:
                title = fields["title"]
                labels = fields["labels"]
            else:
                facts_state = "lookup_failed"
        if facts_state == "bound" and title is None:
            title = f"Issue #{issue}"

    try:
        base = task_base.of_task(labels if bound_task else None, setting, names)
    except task_base.TaskBaseError as exc:
        raise RenderError(str(exc)) from exc

    axes = targets.parse_axes(labels) if labels is not None else {}
    lane = axes.get("lane") or None
    worktree = str(Path(work_dir).resolve())
    # The issue the names are built for: the bound task's, or the placeholder.
    named: int | str = issue if bound_task and issue is not None else "<N>"
    product = [*paths["shipped"], targets.CODE_DOCS_ROOT, *paths["product"]]
    factory = [*targets.factory_places(paths), *paths["factory"]]

    def staged(listed: list[str]) -> list[str]:
        """The paths of ``listed`` that exist: ``git add`` stages nothing at all when one it is given does not, nor
        when a file or a link is written with a trailing ``/``, which means nothing in the setting."""
        return [path.rstrip("/") for path in listed if os.path.lexists(Path(work_dir) / path)]

    return {
        "branch": branch,
        "issue": issue,
        "title": title,
        "labels": labels,
        "lane": lane,
        "kind": axes.get("kind") or None,
        "target": axes.get("target") or None,
        "worktree": worktree,
        "story_file": names.story_path(named) if bound_task else None,
        "task_issue": str(named),
        "task_branch": names.branch(named),
        "task_worktree": worktree if bound_task else "<worktree>",
        "task_story": names.story_path(named),
        # Every other task name a template writes, and the prefix.
        "project_prefix": names.prefix,
        "task_ref": names.ref(named),
        "task_ledger": names.ledger_path(named),
        "task_review_record": names.plan_review_path(named),
        "task_review_dir": names.review_dir(named),
        "branch_form": names.branch("<N>"),
        "ref_form": names.ref("<N>"),
        "parent_story_form": names.story_path("<parent>"),
        # The task's base branch, and its remote-tracking ref.
        "base_branch": base,
        "base_ref": f"origin/{base}",
        # The paths of each target, as written, and those that exist in the worktree.
        "product_paths": product,
        "product_staged": staged(product),
        "factory_paths": factory,
        "factory_staged": staged(factory),
        # The main checkout of the worktree's repository (the worktree itself outside a repository).
        "main_checkout": str(project_settings.main_checkout_of(work_dir) or worktree),
        # The optional pages of the project that exist in the worktree.
        "optional_pages": [page for page in targets.OPTIONAL_PAGES if (Path(work_dir) / page).is_file()],
        "facts_state": facts_state,
        # The word of a phase in session titles and setup's question.
        # A template indexes it with a phase name written in the template.
        "phase_words": dict(PHASE_WORD),
        # The phases of the lanes, which no template writes by itself.
        "first_phases": {each: first_phase(each) for each in LANE_PHASES},
        "implement_phases": {each: implement_phase(each) for each in targets.TARGETS},
    }


# ---------------------------------------------------------------------------
# Rendering
# ---------------------------------------------------------------------------


def _make_env(templates_dir: Path) -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(templates_dir)),
        undefined=jinja2.StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        autoescape=False,
        variable_start_string="[[",
        variable_end_string="]]",
        block_start_string="[%",
        block_end_string="%]",
    )
    # The words of the command that starts a script, for the macro `launched`.
    env.globals["launched_words"] = harness_env.launched
    return env


def _discover_stems(templates_dir: Path) -> list[str]:
    """Sorted ``sph-*`` stems from ``*.md.j2`` minus leading-underscore files."""
    stems: list[str] = []
    for path in sorted(templates_dir.glob("*.md.j2")):
        if path.name.startswith("_"):
            continue
        stems.append(path.name.removesuffix(".md.j2"))
    return stems


def _atomic_write(path: Path, text: str) -> None:
    # Every output-side failure funnels through ``RenderError`` too (the
    # write mirror of the loader-input side): ``mkdir`` / ``mkstemp`` /
    # ``os.replace`` raise ``OSError`` (unwritable or non-dir parent), and
    # the UTF-8 encode raises ``UnicodeEncodeError`` (⊂ ``ValueError``) on a
    # lone surrogate. All are wrapped so the two hooks'
    # ``(ImportError, RenderError)`` catch holds.
    try:
        atomic_write(path, text)
    except (OSError, ValueError) as exc:
        raise RenderError(f"could not write {path}: {exc}") from exc


# ``jinja2``'s loader raises a NON-jinja2 exception on a non-UTF-8 byte,
# ``UnicodeDecodeError`` (⊂ ``ValueError``), at both ``get_template``
# (load) and ``render`` (which re-enters the loader to resolve
# ``extends`` / ``include`` parents). It must funnel through
# ``RenderError`` too, which the two hooks catch.
_LOAD_ERRORS = (jinja2.TemplateError, ValueError)


def _render(env: jinja2.Environment, stem: str, variables: dict) -> str:
    """The template ``<stem>.md.j2`` rendered, ending on one newline."""
    try:
        template = env.get_template(f"{stem}.md.j2")
    except _LOAD_ERRORS as exc:
        raise RenderError(f"failed to load template {stem}: {exc}") from exc
    try:
        text = template.render(**variables)
    except _LOAD_ERRORS as exc:
        raise RenderError(f"failed to render {stem}: {exc}") from exc
    return text.rstrip("\n") + "\n"


def render_text(templates_dir: str | os.PathLike[str], stem: str, variables: dict) -> str:
    """The template ``<stem>.md.j2`` of ``templates_dir`` rendered with ``variables`` alone, for a text that is no
    agent. Reads nothing of the project; raises :class:`RenderError`, a variable that is missing included."""
    return _render(_make_env(Path(templates_dir)), stem, variables)


def render_all(
    work_dir: str | os.PathLike[str],
    *,
    context: dict,
    out_root: str | os.PathLike[str] | None = None,
    templates_dir: str | os.PathLike[str] | None = None,
) -> list[Path]:
    """Render every template; return the files written.

    ``context`` is :func:`build_render_context`'s; each agent's model and
    effort come from ``models.py``, under the context's lane. Writes nothing
    to stdout.

    Raises:
        RenderError: on any Jinja error, output failure, or when a required
            page of the project is missing from ``work_dir`` or a template
            has no model policy row (both raised before any file is
            written).
    """
    work_dir = str(work_dir)
    missing = [page for page in targets.REQUIRED_PAGES if not (Path(work_dir) / page).is_file()]
    if missing:
        raise RenderError(f"required page missing in {work_dir}: {', '.join(missing)}")
    templates_path = Path(templates_dir) if templates_dir is not None else _default_templates_dir(work_dir)
    out_path = Path(out_root) if out_root is not None else Path(work_dir)

    env = _make_env(templates_path)
    stems = _discover_stems(templates_path)
    if not stems:
        raise RenderError(f"no agent templates found in {templates_path}")

    # Pre-pass: every stem gets its model class before anything is written,
    # so a template with no policy row never leaves a half-rendered agent set
    # behind.
    class_for: dict[str, str] = {}
    for stem in stems:
        try:
            class_for[stem] = models.resolve(context.get("lane"), stem)
        except models.ModelPolicyError as exc:
            raise RenderError(f"no model policy row for agent {stem!r}; add it to SPHarness/scripts/models.py") from exc

    written: list[Path] = []
    for stem in stems:
        cls = class_for[stem]
        render_ctx = {
            **context,
            "stem": stem,
            "template": f"{stem}.md.j2",
            "orchestrator": stem in ORCHESTRATORS,
            "lane_aware": stem in LANE_AWARE,
            "model": models.model_for(cls),
            "effort": models.effort_for(cls),
        }
        text = _render(env, stem, render_ctx)
        out = out_path / _AGENTS_DIR / f"{stem}.md"
        _atomic_write(out, text)
        written.append(out)
    _prune_orphans(out_path, stems)
    return written


def _prune_orphans(out_path: Path, stems: list[str]) -> None:
    """Delete rendered ``sph-*.md`` agents that no longer have a template.

    Called only once every template is rendered and written, so a render
    error deletes nothing: a removed phase must not stay launchable from a
    stale file, and a broken render must not strand a worktree without its
    agents. A file that cannot be removed is left in place — the render
    itself succeeded.
    """
    keep = {f"{stem}.md" for stem in stems}
    for path in sorted((out_path / _AGENTS_DIR).glob("sph-*.md")):
        if path.name not in keep:
            with contextlib.suppress(OSError):
                path.unlink()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="render_agents.py",
        description="Render the per-worktree agent files from templates.",
    )
    parser.add_argument(
        "--work-dir",
        default=None,
        help="Worktree to render into (default: current working directory).",
    )
    args = parser.parse_args(argv)
    # Without --work-dir, the current directory; one that is gone stops here, before os.getcwd().
    names = task_names.require_names(args.work_dir or None)
    work_dir = args.work_dir or os.getcwd()
    setting = task_base.require_setting(project_settings.main_checkout_of(work_dir), names)
    targets.require_classes(work_dir)

    try:
        written = render_all(work_dir, context=build_render_context(work_dir, names=names, setting=setting))
    except RenderError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    for path in written:
        print(str(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
