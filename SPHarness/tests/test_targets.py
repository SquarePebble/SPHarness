"""Tests for ``SPHarness/scripts/targets.py`` — the lane domain module.

One truth table, three consumers (``fetch_issue.py``, ``setup_task.py``,
the lane check). These tests pin the shared table itself; per-caller
tests only cover wiring.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from SPHarness.tests._sample import SAMPLE_PRODUCT, SAMPLE_TESTS
from SPHarness.tests.conftest import write_settings


@pytest.fixture(name="targets")
def targets_fixture():
    """Import inside the fixture: ``SPHarness/tests/conftest.py``'s autouse
    fixture inserts ``SPHarness/scripts/`` on ``sys.path`` at fixture time and
    purges the module on teardown (same pattern as ``test_context.py``).
    """
    import targets as mod

    return mod


# ---------------------------------------------------------------------------
# classify() — the closest entry of the setting and of the harness's places
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        (f"{SAMPLE_PRODUCT}/module.py", "product"),
        (f"{SAMPLE_PRODUCT}", "product"),
        ("src/sample2/module.py", "unknown"),
        (f"{SAMPLE_TESTS}/test_module.py", "product"),
        (f"{SAMPLE_TESTS}/", "product"),
        # the closest entry wins: a factory file inside the product's tests
        (f"{SAMPLE_TESTS}/test_build.py", "factory"),
        (f"{SAMPLE_TESTS}/test_build.py.txt", "product"),
        ("scripts/build.sh", "factory"),
        ("README.md", "neutral"),
        ("sub/README.md", "unknown"),
    ],
)
def test_classify_the_samples_paths(targets, tmp_path: Path, path: str, expected: str) -> None:
    """Each entry gives its class to itself and to what is below it."""
    assert targets.Classes(tmp_path).classify(path) == expected


@pytest.mark.real_paths
@pytest.mark.parametrize(
    ("path", "expected"),
    # The harness's own places: no setting lists them.
    [
        ("SPHarness/scripts/verify.py", "factory"),
        (".sph/settings.json", "factory"),
        (".claude/agents/sph-setup-task.md", "factory"),
        ("docs/project/rules.md", "factory"),
        ("AGENTS.md", "factory"),
        ("CLAUDE.md", "factory"),
        # The harness as a submodule: the one path of the project's diff, and the file that declares it.
        ("SPHarness", "factory"),
        (".gitmodules", "factory"),
        ("docs/product/concepts/a-page.md", "product"),
        ("docs/stories/SMP-332.story.md", "neutral"),
        ("docs/epics/SMP-47/README.md", "neutral"),
        # Covered by no entry.
        ("some/random/path.txt", "unknown"),
        ("SPHarness-notes.md", "unknown"),
        ("sub/CLAUDE.md", "unknown"),
        ("", "unknown"),
        (f"{SAMPLE_PRODUCT}/module.py", "unknown"),
    ],
)
def test_the_harness_places_need_no_setting(targets, tmp_path: Path, path: str, expected: str) -> None:
    """With an empty ``paths``, only the harness's own places have a class."""
    write_settings(tmp_path, {"paths": {}})
    assert targets.Classes(tmp_path).classify(path) == expected
    assert not targets.Classes(tmp_path).is_shipped(path)


@pytest.mark.real_paths
def test_the_closest_entry_wins_at_every_depth(targets, tmp_path: Path) -> None:
    """Whatever the order and the list, inside one of the harness's places too."""
    write_settings(
        tmp_path,
        {
            "paths": {
                "factory": ["a/b"],
                "shipped": ["a", "a/b/c/"],
                "product": ["a/b/c/d"],
                "neutral": ["docs/product/x/"],
            }
        },
    )
    found = {path: targets.Classes(tmp_path).classify(path) for path in ("a/z", "a/b/z", "a/b/c/z", "a/b/c/d/z")}
    assert found == {"a/z": "product", "a/b/z": "factory", "a/b/c/z": "product", "a/b/c/d/z": "product"}
    assert [path for path in found if targets.Classes(tmp_path).is_shipped(path)] == ["a/z", "a/b/c/z"]
    assert targets.Classes(tmp_path).classify("docs/product/x/y.md") == "neutral"


@pytest.mark.parametrize(
    ("path", "shipped"),
    [
        (f"{SAMPLE_PRODUCT}/module.py", True),
        (f"{SAMPLE_TESTS}/test_module.py", False),
        ("docs/product/glossary.md", False),
        ("SPHarness/scripts/verify.py", False),
        ("README.md", False),
        (f"somewhere/{SAMPLE_PRODUCT}/module.py", False),
    ],
)
def test_a_release_ships_the_listed_paths_only(targets, tmp_path: Path, path: str, shipped: bool) -> None:
    """The product's tests and docs are product paths that no release ships."""
    assert targets.Classes(tmp_path).is_shipped(path) is shipped


@pytest.mark.real_paths
@pytest.mark.parametrize(
    "place",
    [
        ".sph/",
        ".claude/",
        "docs/project/",
        "docs/product",
        "docs/stories/",
        "docs/epics/",
        "AGENTS.md",
        "CLAUDE.md",
        ".gitmodules",
    ],
)
def test_a_setting_that_lists_a_harness_place_is_refused(targets, tmp_path: Path, place: str) -> None:
    """Under ``shipped`` too: the error names the file and the entry."""
    import project_settings

    path = write_settings(tmp_path, {"paths": {"shipped": [place]}})
    with pytest.raises(project_settings.SettingsError) as exc:
        targets.Classes(tmp_path)
    assert str(exc.value) == (
        f'{path}: paths: shipped: "{place}" is one of the harness\'s own places, which no setting lists'
    )


@pytest.mark.real_paths
@pytest.mark.parametrize("listed", ["product", "factory", "neutral"])
def test_the_harness_is_listed_under_shipped_only(targets, tmp_path: Path, listed: str) -> None:
    """The one place a setting may list, and only where a release ships it."""
    import project_settings

    path = write_settings(tmp_path, {"paths": {listed: ["SPHarness/"]}})
    with pytest.raises(project_settings.SettingsError) as exc:
        targets.Classes(tmp_path)
    assert str(exc.value) == (
        f'{path}: paths: {listed}: "SPHarness/" is one of the harness\'s own places, which a setting lists only under '
        "shipped"
    )


@pytest.mark.real_paths
@pytest.mark.parametrize(
    ("entry", "path", "expected", "shipped"),
    [
        ("SPHarness/", "SPHarness", "product", True),
        ("SPHarness/", "SPHarness/scripts/verify.py", "product", True),
        ("SPHarness/", ".sph/settings.json", "factory", False),
        ("SPHarness/", "docs/product/principles.md", "product", False),
        ("SPHarness/", "docs/stories/SMP-332.story.md", "neutral", False),
        ("SPHarness/", "SPHarness-notes.md", "unknown", False),
        # an entry below it, in another list, still wins for its paths
        ("SPHarness/", "SPHarness/tests/test_targets.py", "factory", False),
        ("SPHarness/", "SPHarness/install/x.yml", "neutral", False),
        ("SPHarness", "SPHarness/scripts/verify.py", "product", True),
    ],
)
def test_a_setting_that_ships_the_harness_makes_it_product(
    targets, tmp_path: Path, entry: str, path: str, expected: str, shipped: bool
) -> None:
    """The harness's own repository: it ships the harness, whose places but this one keep their class."""
    write_settings(
        tmp_path,
        {"paths": {"shipped": [entry], "factory": ["SPHarness/tests/"], "neutral": ["SPHarness/install"]}},
    )
    classes = targets.Classes(tmp_path)
    assert (classes.classify(path), classes.is_shipped(path)) == (expected, shipped)
    assert targets.ships_the_harness(targets.paths(tmp_path))


@pytest.mark.real_paths
def test_a_setting_that_does_not_ship_the_harness(targets, tmp_path: Path) -> None:
    write_settings(tmp_path, {"paths": {"shipped": ["SPHarness-notes/"]}})
    assert not targets.ships_the_harness(targets.paths(tmp_path))


@pytest.mark.real_paths
def test_the_query_stops_on_a_setting_it_cannot_use(
    targets, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 2, nothing classified."""
    tracked = write_settings(tmp_path, {"paths": {"lists": []}})
    monkeypatch.setattr(targets, "REPO_ROOT", tmp_path)
    with pytest.raises(SystemExit) as exc:
        targets.main(["SPHarness/x.py"])
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "bad project settings"
    assert out["detail"].startswith(f"{tracked}: paths")


def test_the_places_of_the_docs(targets) -> None:
    """The project's pages have fixed places; the required and the optional ones."""
    assert (targets.CODE_DOCS_ROOT, targets.PROJECT_DOCS_ROOT) == ("docs/product/", "docs/project/")
    assert targets.REQUIRED_PAGES == (
        "docs/project/context.md",
        "docs/project/rules.md",
        "docs/product/principles.md",
    )
    assert targets.OPTIONAL_PAGES == (
        "docs/product/index.md",
        "docs/product/architecture.md",
        "docs/project/quality-gate.md",
    )


# ---------------------------------------------------------------------------
# parse_axes()
# ---------------------------------------------------------------------------


def test_parse_axes_task_lane(targets) -> None:
    axes = targets.parse_axes(["kind:bug", "target:product"])
    assert axes == {"kind": "bug", "target": "product", "lane": "bug-product"}


def test_parse_axes_unlabelled_is_empty(targets) -> None:
    axes = targets.parse_axes(["bug", "area:engine"])
    assert axes == {"kind": "", "target": "", "lane": ""}


def test_parse_axes_conflicting_axis_is_empty(targets) -> None:
    """Two labels on the same axis → that axis is ambiguous → empty."""
    axes = targets.parse_axes(["target:product", "target:factory", "kind:bug"])
    assert axes["target"] == ""
    assert axes["lane"] == ""


def test_parse_axes_incomplete_has_no_lane(targets) -> None:
    axes = targets.parse_axes(["kind:feature"])
    assert axes["lane"] == ""
    axes = targets.parse_axes(["target:factory"])
    assert axes["lane"] == ""


# ---------------------------------------------------------------------------
# validate_declaration() — THE truth table
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "labels",
    [
        ["kind:feature", "target:factory"],
        ["kind:bug", "target:product", "scale:epic", "area:engine"],
    ],
)
def test_validate_declaration_two_axes(targets, labels: list[str]) -> None:
    """Valid iff exactly one ``kind:*`` and exactly one
    ``target:*``, each holding a known value, whatever else is present."""
    ok, missing, message = targets.validate_declaration(labels)
    assert ok
    assert missing == []
    assert message == ""


@pytest.mark.parametrize(
    ("labels", "expected_missing"),
    [
        (["target:product"], ["kind"]),
        (["kind:bug"], ["target"]),
        pytest.param(["kind:bug", "target:product", "target:factory"], ["target"], id="labels3-expected_missing3"),
        pytest.param(["kind:chore", "target:product"], ["kind"], id="unknown-kind"),
    ],
)
def test_validate_declaration_two_axes_refusals(targets, labels: list[str], expected_missing: list[str]) -> None:
    """A missing, double or unknown-valued axis is refused; ``missing``
    names only ``target`` / ``kind``."""
    ok, missing, message = targets.validate_declaration(labels)
    assert not ok
    assert missing == expected_missing
    first = message.splitlines()[0]
    assert first.startswith("incomplete lane declaration: ")


def test_validate_declaration_empty_labels(targets) -> None:
    ok, missing, message = targets.validate_declaration(["bug"])
    assert not ok
    assert missing == ["target", "kind"]
    # Every printed command is placeholder-free (apart
    # from <N>, which callers substitute) and runnable verbatim — the
    # user-chosen axes are prose, never `a|b` alternatives baked into
    # the command. With nothing to remove, no command is printed at all.
    assert "run exactly as printed" not in message
    assert "kind:bug|kind:feature" not in message
    assert "target:product|target:factory" not in message
    assert "kind:bug / kind:feature" in message
    assert "target:product / target:factory" in message
    assert "user's chosen value" in message


def test_validate_declaration_partial_reports_only_missing_axes(targets) -> None:
    ok, missing, message = targets.validate_declaration(["kind:bug"])
    assert not ok
    assert missing == ["target"]
    # Nothing to remove → NO verbatim command is printed (running one
    # would create junk labels); the choice is prose.
    assert "run exactly as printed" not in message
    assert 'gh issue edit <N> --add-label "' not in message
    assert 'gh issue edit <N> --remove-label "' not in message
    assert "target:product / target:factory" in message
    assert "kind:bug" not in message


def test_validate_declaration_two_kinds_is_invalid(targets) -> None:
    ok, missing, message = targets.validate_declaration(["kind:bug", "kind:feature", "target:product"])
    assert not ok
    assert "kind" in missing
    assert 'gh issue edit <N> --remove-label "kind:bug,kind:feature"' in message


def test_validate_declaration_non_canonical_value_remediation_converges(targets) -> None:
    """A single non-canonical axis value
    (`kind:chore`) fired the missing-axis branch but
    never removed the stray label — obeying the printed remediation
    produced a duplicate-axis failure on the next run (a guaranteed
    second round-trip). The remediation must remove the unrecognized
    label AND prompt the canonical addition, in one executable set."""
    ok, missing, message = targets.validate_declaration(["kind:chore", "target:product"])
    assert not ok
    assert 'gh issue edit <N> --remove-label "kind:chore"' in message
    assert "kind:bug / kind:feature" in message
    # Still executable verbatim: no pipe alternatives anywhere.
    assert "|" not in message


# ---------------------------------------------------------------------------
# __main__ classification query
# ---------------------------------------------------------------------------


def test_main_classifies_paths(targets, capsys: pytest.CaptureFixture[str]) -> None:
    targets.main(["SPHarness/scripts/targets.py", f"{SAMPLE_PRODUCT}/x.py", "mystery.bin"])
    out = capsys.readouterr().out.splitlines()
    assert out == [
        "factory\tSPHarness/scripts/targets.py",
        f"product\t{SAMPLE_PRODUCT}/x.py",
        "unknown\tmystery.bin",
    ]


def test_main_no_args_errors(targets) -> None:
    with pytest.raises(SystemExit):
        targets.main([])
