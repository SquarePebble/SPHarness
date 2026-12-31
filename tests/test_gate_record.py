"""``gate_record.py``: the content that the local gate passed, known by the hash of its files."""

from __future__ import annotations

from pathlib import Path

import pytest

from SPHarness.tests._sample import SAMPLE_BASE, SAMPLE_PRODUCT, Sample, make_submodule, write_files

STORY = "docs/stories/SMP-7.story.md"
SOURCE = f"{SAMPLE_PRODUCT}/__init__.py"


def _hashes(sample: Sample) -> tuple[str, str]:
    """The hash of the working tree, then the one of the commit made from it."""
    import gate_record  # type: ignore[import-not-found]

    before = sample.git("status", "--porcelain").stdout
    tree = gate_record.of_tree(sample.main)
    assert sample.git("status", "--porcelain").stdout == before  # the index is left as it was
    sample.git("add", "-A")
    sample.git("commit", "-q", "--allow-empty", "-m", "all of it")
    return tree, gate_record.of_commit(sample.main, "HEAD")


def test_the_hash_of_a_tree_is_the_one_of_the_commit_made_from_it(sample: Sample) -> None:
    """New, changed, deleted, staged or not, with a name out of ASCII; a neutral file, and one that git ignores, count
    for nothing."""
    write_files(sample.main, {".gitignore": "*.log\n"})
    tree, first = _hashes(sample)
    assert tree == first

    write_files(sample.main, {STORY: "# A story\n", "README.md": "Other words.\n", "a.log": "ignored\n"})
    assert _hashes(sample) == (first, first)

    seen = {first}
    for change in ("new", "changed", "staged", "mode", "deleted"):
        if change == "new":
            write_files(sample.main, {"new é.py": "1\n"})
        elif change == "changed":
            write_files(sample.main, {SOURCE: "2\n"})
        elif change == "staged":
            write_files(sample.main, {SOURCE: "3\n"})
            sample.git("add", SOURCE)
        elif change == "mode":
            (sample.main / SOURCE).chmod(0o755)
        else:
            (sample.main / SOURCE).unlink()
        tree, commit = _hashes(sample)
        assert tree == commit, change
        assert commit not in seen, change
        seen.add(commit)


def test_a_submodule_counts_by_its_commit_and_not_with_files_that_are_not_committed(sample: Sample) -> None:
    import gate_record  # type: ignore[import-not-found]

    write_files(sample.main, {"SPHarness/a.py": "1\n"})
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "the harness")
    harness = make_submodule(sample.root, sample.main)
    before = gate_record.of_commit(sample.main, "HEAD")
    assert gate_record.of_tree(sample.main) == before
    harness.commit_inside(sample.main)
    tree, commit = _hashes(sample)
    assert tree == commit != before
    for name in ("a.py", "new.py"):
        write_files(sample.main, {f"SPHarness/{name}": "not committed\n"})
        with pytest.raises(gate_record.GitError):
            gate_record.of_tree(sample.main)
        harness.git("stash", "-q", "-u", cwd=sample.main / "SPHarness")


def test_the_record_is_read_as_it_was_written_and_anything_else_is_none(tmp_path: Path) -> None:
    import gate_record  # type: ignore[import-not-found]

    assert not gate_record.passed(tmp_path, "abc", SAMPLE_BASE)
    gate_record.write(tmp_path, "abc", SAMPLE_BASE)
    assert gate_record.passed(tmp_path, "abc", SAMPLE_BASE)
    assert not gate_record.passed(tmp_path, "abd", SAMPLE_BASE)
    assert not gate_record.passed(tmp_path, "abc", "integration")
    for text in ("{cut", "[]"):
        (tmp_path / gate_record.RECORD).write_text(text, encoding="utf-8")
        assert not gate_record.passed(tmp_path, "abc", SAMPLE_BASE)


def test_what_arrived_on_the_base_leaves_the_neutral_files_out(sample: Sample) -> None:
    import gate_record  # type: ignore[import-not-found]

    head = sample.git("rev-parse", "HEAD").stdout.strip()

    def arrived(neutral: bool = False) -> tuple[list[str], list[str]]:
        sample.git("fetch", "-q", "origin")
        tip = f"origin/{SAMPLE_BASE}"
        commits = gate_record.commits(sample.main, head, tip, neutral=neutral)
        return gate_record.arrived(sample.main, head, tip), list(commits.values())

    assert arrived() == ([], [])
    sample.push_from_elsewhere({STORY: "# A story\n"}, message="a story")
    assert arrived() == ([], [])
    sample.push_from_elsewhere({SOURCE: None, STORY: "# Another\n"}, message="one away")
    sample.push_from_elsewhere({"b.py": "b\n"}, message="b")
    assert arrived() == (["b.py", SOURCE], ["b", "one away"])
    assert arrived(neutral=True) == (["b.py", SOURCE], ["b", "one away", "a story"])
