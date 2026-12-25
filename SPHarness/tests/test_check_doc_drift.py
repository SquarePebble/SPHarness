"""Tests for ``SPHarness/scripts/check_doc_drift.py``.

The drift checker exists so the doc hierarchy under ``docs/product/``
stays anchored to the source files it claims to ``covers:``. Every
test here drives the script through an isolated ``tmp_path`` repo —
no dependency on the real ``docs/product/`` contents.

The first tests give the changed paths and read the exit code. The next
ones hold a page that is written wrong by hand, what the script prints,
the forms of a path, and the story's ``Doc-OK`` lines.

The autouse ``_add_harness_scripts_to_syspath`` fixture in
``SPHarness/tests/conftest.py`` puts ``SPHarness/scripts/`` on ``sys.path``, so
tests can ``import check_doc_drift`` in-process — both faster than
subprocess and visible to coverage measurement.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_NAMES, SAMPLE_PRODUCT, SAMPLE_TESTS
from SPHarness.tests.conftest import git_commit_all, write_settings

# ---------------------------------------------------------------------------
# Test helpers


def _setup_repo(tmp_path: Path) -> Path:
    """Create a minimal ``repo_root`` layout under ``tmp_path``.

    The drift checker expects ``docs/product/`` and the tracked product
    (the sample's, ``src/sample/``) to live at the repo root. We
    materialize both directories so the tests can drop docs and
    source files into them without further setup.
    """
    (tmp_path / "docs" / "product").mkdir(parents=True)
    (tmp_path / SAMPLE_PRODUCT).mkdir(parents=True)
    return tmp_path


def _make_source(repo: Path, rel: str) -> Path:
    """Touch a file at ``repo/rel`` so a ``covers:`` entry resolves."""
    src = repo / rel
    src.parent.mkdir(parents=True, exist_ok=True)
    src.write_text("# source\n", encoding="utf-8")
    return src


def _write_doc(
    repo: Path,
    slug: str,
    *,
    covers: list[str] | None,
    last_verified: str = "2026-05-19",
    kind: str = "concept",
    subdir: str = "concepts",
) -> Path:
    """Write a doc with the canonical frontmatter shape.

    ``covers=None`` omits the key entirely (mimics an index/glossary
    doc that isn't drift-tracked). ``covers=[]`` writes an empty list.
    """
    lines = [
        "---",
        f"title: Title for {slug}",
        f"slug: {slug}",
        f"kind: {kind}",
    ]
    if covers is not None:
        lines.append("covers:")
        for entry in covers:
            lines.append(f"  - {entry}")
    lines.extend([f"last_verified: {last_verified}", "---", "", f"# {slug}", "", "body", ""])
    doc_path = repo / "docs" / "product" / subdir / f"{slug}.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text("\n".join(lines), encoding="utf-8")
    return doc_path


def _import_module() -> Any:
    """Return the freshly-imported ``check_doc_drift`` module.

    Imported per-test (under the autouse conftest fixture) so the
    syspath setup/teardown stays consistent with the other
    ``SPHarness/tests/`` modules.
    """
    import check_doc_drift  # type: ignore[import-not-found]

    return check_doc_drift


# ---------------------------------------------------------------------------
# The changed paths given with ``--paths``, and the exit code


def test_clean_when_no_changes(tmp_path: Path) -> None:
    """No modified sources → clean gate, exit 0."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0


@pytest.mark.parametrize(
    "text",
    ["# no frontmatter at all\n", "", "--- a dash line of prose\n"],
    ids=["prose", "empty", "prose-dashes"],
)
def test_a_page_with_no_header_is_left_alone(tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str) -> None:
    """A page that does not start with a ``---`` line covers no source; nothing is said of it, and the
    pages next to it are read as before."""
    repo = _setup_repo(tmp_path)
    source = f"{SAMPLE_PRODUCT}/foo.py"
    _make_source(repo, source)
    _write_doc(repo, "foo", covers=[source])
    plain = repo / "docs" / "product" / "plain.md"
    plain.write_text(text, encoding="utf-8")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0
    captured = capsys.readouterr()
    assert "plain.md" not in captured.out + captured.err
    assert mod.main(["--repo-root", str(repo), "--paths", source]) == 1
    captured = capsys.readouterr()
    assert "stale: docs/product/concepts/foo.md" in captured.out
    assert "plain.md" not in captured.out + captured.err


def test_malformed_frontmatter_exits_2(tmp_path: Path) -> None:
    """A header that is opened, with a space after its dashes, and never closed → exit 2."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "bad.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("--- \ntitle: x\n", encoding="utf-8")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2


def test_json_schema_matches(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``--json`` emits the documented schema: stale_docs / missing_covers / malformed_frontmatter."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    mod = _import_module()
    exit_code = mod.main(
        [
            "--repo-root",
            str(repo),
            "--paths",
            f"{SAMPLE_PRODUCT}/foo.py",
            "--json",
        ]
    )
    assert exit_code == 1

    payload = json.loads(capsys.readouterr().out)
    assert set(payload.keys()) >= {"stale_docs", "missing_covers", "malformed_frontmatter"}
    assert isinstance(payload["stale_docs"], list)
    assert len(payload["stale_docs"]) == 1
    entry = payload["stale_docs"][0]
    assert set(entry.keys()) >= {"doc", "stale_sources", "last_verified"}
    assert entry["doc"].endswith("foo.md")
    assert entry["stale_sources"] == [f"{SAMPLE_PRODUCT}/foo.py"]
    assert entry["last_verified"] == "2026-05-19"
    assert payload["missing_covers"] == []
    assert payload["malformed_frontmatter"] == []


def test_ignores_paths_outside_the_tracked_product(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A ``covers:`` entry outside the tracked product → warning only.

    The off-tree path must NOT be added to ``missing_covers`` (which
    would trigger exit 2). A warning lands on stderr instead.
    """
    repo = _setup_repo(tmp_path)
    _make_source(repo, "SPHarness/docs/foo.md")
    _write_doc(repo, "off_tree", covers=["SPHarness/docs/foo.md"])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0
    captured = capsys.readouterr()
    assert "SPHarness/docs/foo.md" in captured.err


def test_a_covered_test_file_of_the_product_is_tracked(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """An entry ``targets.Classes`` gives ``product`` is tracked, a test file of the product included:
    changed alone it fails, changed with its doc it passes, and no warning says it is ignored."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_TESTS}/factories.py")
    _write_doc(repo, "testing", covers=[f"{SAMPLE_TESTS}/factories.py"])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", f"{SAMPLE_TESTS}/factories.py"]) == 1
    assert "stale: docs/product/concepts/testing.md" in capsys.readouterr().out
    assert (
        mod.main(
            ["--repo-root", str(repo), "--paths", f"{SAMPLE_TESTS}/factories.py", "docs/product/concepts/testing.md"]
        )
        == 0
    )
    assert "ignored" not in capsys.readouterr().err


def test_an_entry_under_the_code_docs_root_is_not_tracked(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """The code docs are product, but a doc covering another doc is not drift-tracked."""
    repo = _setup_repo(tmp_path)
    _write_doc(repo, "other", covers=None)
    _write_doc(repo, "index", covers=["docs/product/concepts/other.md"])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", "docs/product/concepts/other.md"]) == 0
    assert "docs/product/concepts/other.md" in capsys.readouterr().err


@pytest.mark.parametrize(
    "entry",
    [
        f"./{SAMPLE_PRODUCT}/foo.py",
        f"{SAMPLE_PRODUCT}//foo.py",
        f"{SAMPLE_PRODUCT}/../sample/foo.py",
        f"{SAMPLE_PRODUCT}/foo.py/",
    ],
)
def test_a_covers_entry_is_read_however_it_is_written(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entry: str
) -> None:
    """Else its page would leave the check, and nobody would know."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[entry])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", f"{SAMPLE_PRODUCT}/foo.py"]) == 1
    captured = capsys.readouterr()
    assert f"stale: docs/product/concepts/foo.md (sources: {SAMPLE_PRODUCT}/foo.py;" in captured.out
    assert captured.err == ""


@pytest.mark.parametrize(
    "entry",
    [
        "scr/sample/foo.py",
        "./docs/product/concepts/gone.md",
        "../elsewhere.py",
        f"{SAMPLE_PRODUCT}/Foo.py",
        f"{SAMPLE_PRODUCT.upper()}/foo.py",
    ],
)
def test_a_covers_entry_that_does_not_exist_fails_wherever_it_points(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], entry: str
) -> None:
    """A directory with a typo is no longer the product's: the entry still names no file. One that leads out of the
    repository names none of its files either, though the file is there on this machine. Nor does one in another letter
    case, though a disk that ignores the case finds the file: git and CI do not."""
    repo = _setup_repo(tmp_path / "repo")
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    (tmp_path / "elsewhere.py").touch()
    _write_doc(repo, "foo", covers=[entry])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--json", "--paths"]) == 2
    assert json.loads(capsys.readouterr().out)["missing_covers"] == [f"docs/product/concepts/foo.md::{entry}"]


# ---------------------------------------------------------------------------
# No ``--paths``, a page written wrong by hand, and the two outputs


def test_without_paths_the_check_refuses_to_run(tmp_path: Path) -> None:
    """No ``--paths`` is a usage error, never "nothing changed", which would pass."""
    with pytest.raises(SystemExit) as exc:
        _import_module().main(["--repo-root", str(_setup_repo(tmp_path))])
    assert exc.value.code == 2


def test_malformed_yaml_payload(tmp_path: Path) -> None:
    """YAML that can't be parsed → malformed, exit 2."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "yaml_bad.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text(
        "---\n:\n  - this is\n   - intentionally invalid yaml mapping\n---\n\nbody\n",
        encoding="utf-8",
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2


def test_malformed_frontmatter_not_a_mapping(tmp_path: Path) -> None:
    """Frontmatter whose YAML payload is a list (not a dict) → malformed."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "list_fm.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("---\n- foo\n- bar\n---\n\nbody\n", encoding="utf-8")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2


def test_malformed_covers_not_a_list(tmp_path: Path) -> None:
    """``covers: <string>`` instead of a list → malformed."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "bad_covers_scalar.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text(
        f"---\ntitle: x\nslug: x\nkind: concept\ncovers: {SAMPLE_PRODUCT}/x.py\n---\n\nbody\n",
        encoding="utf-8",
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2


@pytest.mark.parametrize(
    "item",
    ["123", f"{SAMPLE_PRODUCT}/x.py: the parser", f"[{SAMPLE_PRODUCT}/x.py]"],
    ids=["number", "mapping", "list"],
)
def test_malformed_covers_item_not_string(tmp_path: Path, capsys: pytest.CaptureFixture[str], item: str) -> None:
    """A ``covers:`` list with a non-string item → malformed, and the page is named."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "bad_covers_item.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text(
        f"---\ntitle: x\nslug: x\nkind: concept\ncovers:\n  - {item}\n---\n\nbody\n",
        encoding="utf-8",
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2
    assert "malformed: docs/product/concepts/bad_covers_item.md" in capsys.readouterr().out.splitlines()


def test_doc_without_covers_is_not_tracked(tmp_path: Path) -> None:
    """A doc without a ``covers:`` key (like ``index.md``) is silently skipped."""
    repo = _setup_repo(tmp_path)
    _write_doc(repo, "index", covers=None, subdir=".")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0


def test_docs_root_missing_is_clean(tmp_path: Path) -> None:
    """No ``docs/product/`` tree → clean (nothing to check)."""
    # Don't call _setup_repo here — we want docs/product/ to NOT exist.
    (tmp_path / SAMPLE_PRODUCT).mkdir(parents=True)

    mod = _import_module()
    assert mod.main(["--repo-root", str(tmp_path), "--paths"]) == 0


def test_text_output_for_stale(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Non-JSON mode prints stale-doc lines to stdout."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    mod = _import_module()
    exit_code = mod.main(
        [
            "--repo-root",
            str(repo),
            "--paths",
            f"{SAMPLE_PRODUCT}/foo.py",
        ]
    )
    assert exit_code == 1
    out = capsys.readouterr().out
    assert "foo.md" in out
    assert "stale" in out.lower()


def test_text_output_for_missing_covers(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Non-JSON mode prints missing-covers lines to stdout."""
    repo = _setup_repo(tmp_path)
    _write_doc(repo, "gone", covers=[f"{SAMPLE_PRODUCT}/gone.py"])

    mod = _import_module()
    exit_code = mod.main(["--repo-root", str(repo), "--paths"])
    assert exit_code == 2
    out = capsys.readouterr().out
    assert "gone.py" in out
    assert "gone.md" in out


def test_text_output_for_malformed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Non-JSON mode prints malformed-doc lines to stdout."""
    repo = _setup_repo(tmp_path)
    bad = repo / "docs" / "product" / "concepts" / "bad.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("---\nnever closed\n", encoding="utf-8")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2
    out = capsys.readouterr().out
    assert "bad.md" in out
    assert "malformed" in out.lower()


def test_last_verified_non_date_string_stringified(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A quoted ``last_verified`` value (or non-date) is stringified verbatim.

    PyYAML parses ``last_verified: 2026-05-19`` as ``datetime.date``;
    we want to preserve quoted strings (e.g., ``"unknown"``) as-is.
    Exercises the ``str(value)`` fallback in
    ``_stringify_last_verified``.
    """
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    bad_lv = repo / "docs" / "product" / "concepts" / "foo.md"
    bad_lv.parent.mkdir(parents=True, exist_ok=True)
    bad_lv.write_text(
        "---\n"
        "title: foo\n"
        "slug: foo\n"
        "kind: concept\n"
        "covers:\n"
        f"  - {SAMPLE_PRODUCT}/foo.py\n"
        'last_verified: "unknown"\n'
        "---\n\nbody\n",
        encoding="utf-8",
    )

    mod = _import_module()
    exit_code = mod.main(
        [
            "--repo-root",
            str(repo),
            "--paths",
            f"{SAMPLE_PRODUCT}/foo.py",
            "--json",
        ]
    )
    assert exit_code == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["stale_docs"][0]["last_verified"] == "unknown"


def test_json_schema_for_missing_and_malformed(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """JSON output carries both ``missing_covers`` and ``malformed_frontmatter``."""
    repo = _setup_repo(tmp_path)
    _write_doc(repo, "gone", covers=[f"{SAMPLE_PRODUCT}/gone.py"])
    bad = repo / "docs" / "product" / "concepts" / "bad.md"
    bad.parent.mkdir(parents=True, exist_ok=True)
    bad.write_text("---\nnever closed\n", encoding="utf-8")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", "--json"]) == 2
    payload = json.loads(capsys.readouterr().out)
    assert payload["stale_docs"] == []
    assert any("gone.py" in entry for entry in payload["missing_covers"])
    assert any("bad.md" in entry for entry in payload["malformed_frontmatter"])


# ---------------------------------------------------------------------------
# Robustness: odd paths, odd files


# ``--paths`` doesn't normalize path forms


def test_paths_flag_accepts_absolute_paths(tmp_path: Path) -> None:
    """An absolute path inside the repo is normalized to a relative POSIX form."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    mod = _import_module()
    abs_source = str(repo / SAMPLE_PRODUCT / "foo.py")
    assert mod.main(["--repo-root", str(repo), "--paths", abs_source]) == 1


def test_paths_flag_accepts_dot_prefix(tmp_path: Path) -> None:
    """A leading ``./`` is stripped before matching."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    mod = _import_module()
    assert (
        mod.main(
            [
                "--repo-root",
                str(repo),
                "--paths",
                f"./{SAMPLE_PRODUCT}/foo.py",
            ]
        )
        == 1
    )


def test_paths_flag_absolute_outside_repo_kept_as_is(tmp_path: Path) -> None:
    """An absolute path outside ``repo_root`` keeps its absolute form.

    The normalizer can't relativize it; the entry is then simply
    irrelevant to drift detection (no source matches), so the gate
    stays clean.
    """
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    _write_doc(repo, "foo", covers=[f"{SAMPLE_PRODUCT}/foo.py"])

    # Use ``/etc/hostname`` as a stable absolute path that won't be
    # under ``repo``. On systems where it doesn't exist, the test is
    # still valid because we only care about path-string handling.
    outside = "/etc/hostname"

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", outside]) == 0


# Closing-delimiter / line-ending robustness


def test_frontmatter_without_trailing_newline_is_valid(tmp_path: Path) -> None:
    """A doc that ends with ``---`` (no trailing newline) is accepted."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    doc_path = repo / "docs" / "product" / "concepts" / "foo.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(
        "---\n"
        "title: foo\n"
        "slug: foo\n"
        "kind: concept\n"
        "covers:\n"
        f"  - {SAMPLE_PRODUCT}/foo.py\n"
        "last_verified: 2026-05-19\n"
        "---",  # no trailing newline; no body
        encoding="utf-8",
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0


# UTF-8 BOM at start of doc


def test_doc_with_utf8_bom_parses_correctly(tmp_path: Path) -> None:
    """A doc saved with a UTF-8 BOM (Windows editors) is not flagged malformed."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    doc_path = repo / "docs" / "product" / "concepts" / "foo.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_bytes(
        b"\xef\xbb\xbf"  # UTF-8 BOM
        b"---\n"
        b"title: foo\n"
        b"slug: foo\n"
        b"kind: concept\n"
        b"covers:\n" + f"  - {SAMPLE_PRODUCT}/foo.py\n".encode() + b"last_verified: 2026-05-19\n"
        b"---\n"
        b"\n"
        b"body\n"
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0


# Leading whitespace on covers entry


def test_covers_entry_with_stray_whitespace_is_normalized(tmp_path: Path) -> None:
    """``covers:`` entries with stray leading/trailing whitespace still resolve.

    A YAML quoted-string indent can produce
    ``"  src/sample/foo.py"``, which previously
    failed the tracked-prefix check and was treated as off-tree
    (warning only).
    """
    repo = _setup_repo(tmp_path)
    _make_source(repo, f"{SAMPLE_PRODUCT}/foo.py")
    doc_path = repo / "docs" / "product" / "concepts" / "foo.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(
        "---\n"
        "title: foo\n"
        "slug: foo\n"
        "kind: concept\n"
        "covers:\n"
        f'  - "  {SAMPLE_PRODUCT}/foo.py  "\n'
        "last_verified: 2026-05-19\n"
        "---\n",
        encoding="utf-8",
    )

    mod = _import_module()
    # The normalized entry resolves under the tracked product,
    # so modifying that source flags drift on the doc.
    exit_code = mod.main(
        [
            "--repo-root",
            str(repo),
            "--paths",
            f"{SAMPLE_PRODUCT}/foo.py",
        ]
    )
    assert exit_code == 1


# Directory ``covers:`` entries


def test_covers_entry_pointing_to_directory_is_malformed(tmp_path: Path) -> None:
    """A ``covers:`` entry pointing to a directory is flagged malformed.

    Directory entries don't cascade to their contents, so accepting
    them silently misses every drift inside that directory. Explicit
    rejection is the safer contract.
    """
    repo = _setup_repo(tmp_path)
    # Create a directory inside the tracked tree.
    (repo / SAMPLE_PRODUCT / "core").mkdir(parents=True, exist_ok=True)
    _write_doc(repo, "dir_covers", covers=[f"{SAMPLE_PRODUCT}/core"])

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2


# Links


def test_a_link_that_leads_nowhere_is_skipped(tmp_path: Path) -> None:
    """The lock file an editor puts beside an open page (Emacs's ``.#foo.md``) is a link to no file: the pages are
    read as without it."""
    repo = _setup_repo(tmp_path)
    source = f"{SAMPLE_PRODUCT}/foo.py"
    _make_source(repo, source)
    page = _write_doc(repo, "foo", covers=[source])
    (page.parent / ".#foo.md").symlink_to("someone@host.123:1")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 0
    assert mod.main(["--repo-root", str(repo), "--paths", source]) == 1


# Misleading "NoneType" message when ``covers:`` is null


def test_null_covers_value_emits_clear_message(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """``covers:`` with no value yields a help-tier message, not 'NoneType'."""
    repo = _setup_repo(tmp_path)
    doc_path = repo / "docs" / "product" / "concepts" / "nullc.md"
    doc_path.parent.mkdir(parents=True, exist_ok=True)
    doc_path.write_text(
        "---\n"
        "title: nullc\n"
        "slug: nullc\n"
        "kind: concept\n"
        "covers:\n"  # no value → parses to None
        "last_verified: 2026-05-19\n"
        "---\n",
        encoding="utf-8",
    )

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths"]) == 2
    err = capsys.readouterr().err
    # The legacy message would say "NoneType"; the new message names
    # the actionable fix.
    assert "covers" in err.lower()
    assert "omit the key" in err or "covers: []" in err


# ``--repo-root`` validation


def test_nonexistent_repo_root_exits_nonzero(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A non-existent ``--repo-root`` exits with a clear non-zero error code."""
    missing = tmp_path / "does_not_exist"
    assert not missing.exists()

    mod = _import_module()
    exit_code = mod.main(["--repo-root", str(missing), "--paths"])
    assert exit_code != 0
    err = capsys.readouterr().err
    assert "repo-root" in err.lower() or str(missing) in err


# ---------------------------------------------------------------------------
# The story's ``Doc-OK`` lines


SOURCE = f"{SAMPLE_PRODUCT}/foo.py"
DOC = "docs/product/concepts/foo.md"


def _stale_repo(tmp_path: Path) -> Path:
    """A repo where changing ``SOURCE`` alone leaves ``DOC`` stale."""
    repo = _setup_repo(tmp_path)
    _make_source(repo, SOURCE)
    _write_doc(repo, "foo", covers=[SOURCE])
    return repo


def _write_story(repo: Path, issue: int, body: str) -> Path:
    story = repo / SAMPLE_NAMES.story_path(issue)
    story.parent.mkdir(parents=True, exist_ok=True)
    story.write_text(body, encoding="utf-8")
    return story


def test_doc_ok_line_in_the_given_story_satisfies_the_doc(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _stale_repo(tmp_path)
    story = _write_story(repo, 12, f"# Story\n\nSome text.\n\nDoc-OK: {DOC} — only a log message changed\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", str(story), "--paths", SOURCE]) == 0
    assert f"doc-ok: {DOC} — only a log message changed" in capsys.readouterr().out


@pytest.mark.parametrize(
    "line",
    [
        f"- Doc-OK: `{DOC}` — a bullet, the path in backticks",
        f"  Doc-OK: {DOC} - a plain dash",
    ],
)
def test_doc_ok_line_tolerates_markdown_dressing(tmp_path: Path, line: str) -> None:
    repo = _stale_repo(tmp_path)
    story = _write_story(repo, 12, f"{line}\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", str(story), "--paths", SOURCE]) == 0


@pytest.mark.parametrize(
    "line",
    [f"Doc-OK: {DOC}", "Doc-OK: docs/product/concepts/other.md — the wrong doc"],
    ids=["no-reason", "another-doc"],
)
def test_a_line_that_declares_nothing_leaves_the_doc_stale(tmp_path: Path, line: str) -> None:
    repo = _stale_repo(tmp_path)
    story = _write_story(repo, 12, f"{line}\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", str(story), "--paths", SOURCE]) == 1


def test_story_is_found_from_the_task_branch(tmp_path: Path) -> None:
    repo = _stale_repo(tmp_path)
    _write_story(repo, 34, f"Doc-OK: {DOC} — not concerned\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--branch", SAMPLE_NAMES.branch(34), "--paths", SOURCE]) == 0
    # Another task's story, and a branch that is no task branch, declare nothing.
    assert mod.main(["--repo-root", str(repo), "--branch", SAMPLE_NAMES.branch(35), "--paths", SOURCE]) == 1
    assert mod.main(["--repo-root", str(repo), "--branch", "harness-simplification", "--paths", SOURCE]) == 1


def test_story_is_found_from_the_current_branch(tmp_path: Path) -> None:
    repo = _stale_repo(tmp_path)
    _write_story(repo, 34, f"Doc-OK: {DOC} — not concerned\n")
    subprocess.run(["git", "init", "-q", "-b", SAMPLE_NAMES.branch(34), str(repo)], check=True)

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--paths", SOURCE]) == 0


def test_without_a_story_only_a_modified_doc_satisfies(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A branch that is no task branch has no story: the check still runs."""
    repo = _stale_repo(tmp_path)

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--branch", SAMPLE_BASE, "--paths", SOURCE]) == 1
    assert mod.main(["--repo-root", str(repo), "--branch", SAMPLE_BASE, "--paths", SOURCE, DOC]) == 0
    capsys.readouterr()


def test_stale_doc_output_names_both_ways_out(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _stale_repo(tmp_path)
    story = _write_story(repo, 12, "# Story\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", str(story), "--paths", SOURCE]) == 1
    out = capsys.readouterr().out
    assert f"update {DOC}" in out
    assert SAMPLE_NAMES.story_path(12) in out
    assert f"Doc-OK: {DOC} — " in out


def test_missing_story_file_exits_2(tmp_path: Path) -> None:
    repo = _stale_repo(tmp_path)

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", SAMPLE_NAMES.story_path(99), "--paths", SOURCE]) == 2


def test_json_reports_the_story_and_the_declared_docs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _stale_repo(tmp_path)
    story = _write_story(repo, 12, f"Doc-OK: {DOC} — not concerned\n")

    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--story", str(story), "--paths", SOURCE, "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["stale_docs"] == []
    assert payload["doc_ok"] == [{"doc": DOC, "reason": "not concerned"}]
    assert payload["story"] == SAMPLE_NAMES.story_path(12)


# ---------------------------------------------------------------------------
# The story of another prefix, and settings that cannot give it


def _git_repo(tmp_path: Path, settings: str) -> Path:
    """A stale repo that is a git main checkout, with ``settings`` as its tracked settings file."""
    repo = _stale_repo(tmp_path)
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    write_settings(repo, settings)
    return repo


@pytest.mark.real_task_names
def test_another_prefix_finds_its_story(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    repo = _git_repo(tmp_path, json.dumps({"project_prefix": "ZZ"}))
    story = repo / "docs" / "stories" / "ZZ-7.story.md"
    story.parent.mkdir(parents=True)
    story.write_text(f"Doc-OK: {DOC} — not concerned\n", encoding="utf-8")
    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--branch", "ZZ_7", "--paths", SOURCE, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["story"] == "docs/stories/ZZ-7.story.md"
    assert mod.main(["--repo-root", str(repo), "--branch", "SMP_7", "--paths", SOURCE]) == 1


@pytest.mark.real_task_names
@pytest.mark.parametrize(
    ("branch", "paths", "code"),
    [("ZZ_7", [], 0), (SAMPLE_BASE, [SOURCE], 1)],
    ids=["no-drift", "not-a-task-branch"],
)
def test_the_prefix_is_not_read_without_a_story_lookup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, branch: str, paths: list[str], code: int
) -> None:
    import project_settings  # type: ignore[import-not-found]

    repo = _git_repo(tmp_path, "not json")
    monkeypatch.setattr(project_settings, "project_prefix", lambda _main: (_ for _ in ()).throw(AssertionError("read")))
    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--branch", branch, "--paths", *paths]) == code


@pytest.mark.real_paths
def test_paths_that_cannot_be_used_stop_the_check(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Exit 2, even with nothing modified: without them no doc is tracked, which would pass."""
    repo = _git_repo(tmp_path, json.dumps({"paths": []}))
    with pytest.raises(SystemExit) as exc:
        _import_module().main(["--repo-root", str(repo), "--paths"])
    assert exc.value.code == 2
    out = json.loads(capsys.readouterr().out)
    assert out["error"] == "bad project settings"
    assert out["detail"].startswith(f"{repo.resolve() / '.sph' / 'settings.json'}: paths")


@pytest.mark.real_paths
def test_the_paths_of_the_checked_tree_say_what_is_tracked(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """A worktree that classifies the source otherwise than the main checkout."""
    repo = _git_repo(tmp_path, json.dumps({"paths": {"shipped": [SOURCE]}}))
    git_commit_all(repo)
    work = tmp_path / "wt"
    subprocess.run(["git", "-C", str(repo), "worktree", "add", "-q", "-b", "feature", str(work)], check=True)
    write_settings(work, {"paths": {"factory": [SOURCE]}})
    mod = _import_module()
    assert mod.main(["--repo-root", str(repo), "--branch", "feature", "--paths", SOURCE]) == 1
    assert mod.main(["--repo-root", str(work), "--branch", "feature", "--paths", SOURCE]) == 0
    assert "ignored (not drift-tracked)" in capsys.readouterr().err
