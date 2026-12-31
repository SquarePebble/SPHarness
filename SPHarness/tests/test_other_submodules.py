"""``SPHarness/scripts/other_submodules.py``: what git says of the project's own submodules, and the commands that bring them
to what is recorded.

Each case starts from the project with a library of ``SPHarness/tests/_library.py``. Where commands are given, they are run
there, as the user does: only git proves them. What the finish says of all this is in
``SPHarness/tests/test_finish_steps.py``, and its whole command in ``SPHarness/tests/test_finish_task.py``.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._library import (
    IN_PLACE,
    LIBRARY,
    MOVED,
    NESTED,
    OUT_OF_PLACE,
    WAYS,
    Library,
    library_project,
    read_only_library,
)
from SPHarness.tests._sample import SAMPLE_BASE, Recorded, Sample, commit_on, write_files

HERE = f"origin/{SAMPLE_BASE}"


@pytest.fixture
def others() -> Any:
    import other_submodules  # type: ignore[import-not-found]

    return other_submodules


@pytest.fixture
def library(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Library:
    return library_project(tmp_path, monkeypatch)


@pytest.fixture
def shared(monkeypatch: pytest.MonkeyPatch) -> Library:
    """The library that the tests which only read it share."""
    return read_only_library(monkeypatch)


def _run(tree: Path, commands: list[str], *, stops: bool = False) -> str:
    """Run ``commands`` in ``tree``, as the message gives them; what they say when one ``stops``."""
    assert commands and not any("rm " in command for command in commands), commands
    done = subprocess.run(["bash", "-ec", " && ".join(commands)], cwd=tree, check=False, capture_output=True, text=True)
    assert (done.returncode != 0) is stops, f"{commands}\n{done.stderr}"
    return done.stderr


def _to_recorded(others: Any, tree: Path, *, gone: bool = True) -> Any:
    """What to run in ``tree`` for the submodules that git left behind there."""
    left = others.behind(tree, gone=gone)
    ways = {each.folder: each.way for each in left if each.way is not None}
    return others.to_run(tree, ways, facts=len(ways) < len(left))


def _why(others: Any, tree: Path) -> list[tuple[str | None, str, str]]:
    """The submodules left behind in ``tree``: where each is recorded, its folder, and why."""
    return [(each.path, each.folder, each.why) for each in others.behind(tree, gone=True)]


# --------------------------------------------------------------------------- #
# What a commit of the base changes
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("how", WAYS)
def test_what_the_base_did_is_told(others: Any, shared: Library, how: str) -> None:
    """The submodules concerned, by their names and folders, and the facts of each, in one line."""
    commit = shared.way(how).commit
    folders = {"one more": {"more": ["more"]}, "a fork at its place": {LIBRARY: [LIBRARY], "fork": [LIBRARY]}}
    moved = {LIBRARY: [LIBRARY, MOVED]} if how.startswith("renamed") else {LIBRARY: [LIBRARY]}
    assert others.changed(shared.work, commit) == folders.get(how, moved)

    [(_, line)] = others.done_by(shared.work, "HEAD", commit).items()
    listed = [entry for entry in shared.git("ls-tree", "-r", commit).splitlines() if entry.startswith("160000")]
    new = {entry.partition("\t")[2]: entry.split()[2][:10] for entry in listed}
    said = {
        "another version": (f"{LIBRARY}: version {new.get(LIBRARY)}, it was {shared.head()[:10]}",),
        "another version of its own submodule": (f"{LIBRARY}: version {new.get(LIBRARY)}",),
        "a version without its own submodule": (f"{LIBRARY}: version {new.get(LIBRARY)}",),
        "another address": (f"{LIBRARY}: version", str(new.get(LIBRARY)), "elsewhere.git"),
        "one more": (f"more: added, at the version {new.get('more')}", "library.git"),
        "removed": (f"{LIBRARY}: removed",),
        "renamed": (f"{LIBRARY}: moved to {MOVED}", str(new.get(MOVED))),
        "renamed, at another address": (f"{LIBRARY}: moved to {MOVED}", str(new.get(MOVED)), "elsewhere.git"),
        "a fork at its place": (f"{LIBRARY}: replaced by another submodule", str(new.get(LIBRARY)), "fork.git"),
        "plain files at its place": (f"{LIBRARY}: removed", "out of the way before the merge"),
    }[how]
    assert [words for words in said if words not in line] == [], line
    assert ("out of the way" in line) is (how == "plain files at its place")


def test_the_base_is_blamed_for_its_own_changes_alone(others: Any, library: Library) -> None:
    """The task moved a submodule and has another one: the base only took a new version of the first."""
    old = library.head()
    (library.work / "vendor").mkdir()
    library.git("mv", LIBRARY, MOVED)
    library.git("submodule", "--quiet", "add", library.address("library.git"), "newlib")
    library.git("commit", "-q", "-m", "move it, and a new one")
    new = library.version({"lib.py": "2\n"})
    [(name, line)] = others.done_by(library.work, "HEAD", library.base({LIBRARY: new})).items()
    assert name == LIBRARY and new.commit[:10] in line and old[:10] in line
    assert "moved" not in line and "removed" not in line


def test_a_submodule_that_the_task_alone_changes_is_not_told(others: Any, library: Library) -> None:
    library.git("fetch", "-q", "origin", "second", cwd=library.inside)
    library.git("checkout", "-q", "FETCH_HEAD", cwd=library.inside)
    library.git("commit", "-q", "-a", "-m", "take it")
    assert others.done_by(library.work, "HEAD", library.base({"theirs.txt": "theirs\n"})) == {}


def test_a_file_in_the_place_of_a_parent_folder_is_told(others: Any, library: Library) -> None:
    """The merge would delete the folder of the submodule, or refuse to start."""
    library.base_takes("renamed")
    library.merge()
    shutil.rmtree(library.inside)
    library.fill()
    tip = library.base({MOVED: None, ".gitmodules": None, "vendor": "a file\n"})
    [line] = others.done_by(library.work, "HEAD", tip).values()
    assert f"{MOVED}: removed" in line and "out of the way before the merge" in line


def test_what_the_base_did_is_told_beside_a_gitmodules_in_conflict(others: Any, library: Library) -> None:
    """Git cannot read that file: that is not a project with no submodule."""
    import harness_submodule  # type: ignore[import-not-found]

    declared, new = library.declared(), library.version({"lib.py": "2\n"})
    write_files(library.work, {".gitmodules": f"{declared}# mine\n"})
    library.git("commit", "-q", "-a", "-m", "mine")
    tip = library.base({".gitmodules": f"{declared}# theirs\n", LIBRARY: new})
    head = library.git("rev-parse", "HEAD")
    subprocess.run(["git", "merge", "-q", HERE], cwd=library.work, check=False, capture_output=True)
    with pytest.raises(harness_submodule.GitError):
        others.behind(library.work)
    [line] = others.done_by(library.work, head, tip).values()
    assert new.commit[:10] in line


# --------------------------------------------------------------------------- #
# The commands before a merge
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("how", IN_PLACE)
def test_the_commands_bring_each_submodule_to_the_new_version(others: Any, library: Library, how: str) -> None:
    """And the files that git ignores stay."""
    way = library.base_takes(how)
    found = others.by_hand(library.work, way.commit)
    assert (found.lacking, found.facts, found.displaced, found.guarded) == ([], False, [], how != "one more")
    library.merge()
    if how == "one more":
        assert found.commands == []
    else:
        _run(library.work, found.commands)
    files = {name: library.work / name for name in way.holds}
    assert {name: path.read_text() if path.is_file() else None for name, path in files.items()} == way.holds
    # The project's step fills a new one: until then, it is no change.
    assert library.git("status", "--porcelain") == ""


@pytest.mark.parametrize("how", OUT_OF_PLACE)
def test_a_submodule_that_does_not_keep_its_place_gets_no_command(others: Any, library: Library, how: str) -> None:
    below = [library.inside / "dep"] if how == "a version without its own submodule" else []
    assert others.by_hand(library.work, library.way(how).commit) == others.Run([], False, [], True, below)


@pytest.mark.parametrize("why", ["never pushed", "no answer", "its own submodule never pushed", "a former address"])
def test_a_version_that_its_origin_does_not_give_is_lacking(others: Any, library: Library, why: str) -> None:
    """With who was asked, and no command; once the version can be had, the commands update in place. A copy that asks a
    former address is no such case: the recorded one is asked too."""
    inside, asked, copy = library.inside, library.repository, library.root / "copy.git"
    away = asked.with_suffix(".away")
    if why == "its own submodule never pushed":
        # Made in a copy of the repository, which is pushed at the end.
        inside, asked = inside / "dep", library.nested
        library.git("clone", "-q", "--bare", str(asked), str(copy))
        missing = commit_on(copy, SAMPLE_BASE, {"dep.py": "never pushed\n"})
        new = library.version({"dep": Recorded(missing)})
    elif why == "never pushed":
        library.git("clone", "-q", "--bare", str(asked), str(copy))
        new = Recorded(missing := commit_on(copy, SAMPLE_BASE, {"lib.py": "never pushed\n"}))
    else:
        new = library.version({"lib.py": "2\n"})
        missing = new.commit
    if why == "a former address":
        library.git("config", "remote.origin.url", library.address("former.git"), cwd=inside)
    elif why == "no answer":
        asked.rename(away)
    commit = library.base({LIBRARY: new})
    found = others.by_hand(library.work, commit)
    if why != "a former address":
        assert found == others.Run([], False, [(inside, missing, [library.address(asked.name)])], False, [])
        if why == "no answer":
            away.rename(asked)
        else:
            library.git("push", "-q", str(asked), SAMPLE_BASE, cwd=copy)
        found = others.by_hand(library.work, commit)
    library.merge()
    _run(library.work, found.commands)
    assert library.status() == ""
    assert library.git("config", "remote.origin.url", cwd=library.inside) == library.address("library.git")


@pytest.mark.parametrize("former", [False, True])
def test_a_relative_address_is_compared_as_git_reads_it(others: Any, library: Library, former: bool) -> None:
    """From the origin of the project: the copy that asks it has no other address to ask."""
    declared = library.declared().replace(library.address("library.git"), "../library.git")
    library.base({".gitmodules": declared})
    library.merge()
    library.git("submodule", "--quiet", "sync", "--", LIBRARY)
    if former:
        library.git("config", "remote.origin.url", str(library.root / "former.git"), cwd=library.inside)
    [lacking] = others.by_hand(library.work, library.base({LIBRARY: Recorded("1" * 40)})).lacking
    assert lacking.asked == [*([str(library.root / "former.git")] if former else []), str(library.repository)]


def test_the_former_address_of_a_nested_submodule_is_corrected(others: Any, library: Library) -> None:
    library.git("config", "remote.origin.url", library.address("former.git"), cwd=library.inside / "dep")
    way = library.base_takes("another version of its own submodule")
    found = others.by_hand(library.work, way.commit)
    library.merge()
    _run(library.work, found.commands)
    assert (library.work / NESTED / "dep.py").read_text() == "2\n"
    asks = library.git("config", "remote.origin.url", cwd=library.inside / "dep")
    assert asks == library.address("nested.git")


# --------------------------------------------------------------------------- #
# The work that the folders hold
# --------------------------------------------------------------------------- #


def test_all_the_work_of_a_submodule_is_named(others: Any, library: Library) -> None:
    """At every depth, a line for each; a setting hides it from git's status."""
    library.git("config", f"submodule.{LIBRARY}.ignore", "all")
    write_files(library.inside, {"mine.txt": "mine\n"})
    dep = library.inside / "dep"
    library.git("switch", "-q", "-c", "mine", cwd=dep)
    library.git("commit", "-q", "--allow-empty", "-m", "mine", cwd=dep)
    library.git("switch", "-q", "--detach", "HEAD^", cwd=dep)
    outer, nested = others.work_in(library.inside)
    assert f"{library.inside} holds 1 file(s)" in outer and f"{dep} holds 1 commit(s)" in nested


@pytest.mark.on_machine
def test_a_folder_under_another_letter_case_is_the_same_one(others: Any, sample: Sample) -> None:
    """As after a rename by the case alone, on a volume that ignores it: its unpushed commit is named. A clone is enough for
    it, which has its origin as a submodule has."""
    other = sample.main.with_name(sample.main.name.upper())
    if not other.exists():
        pytest.skip("this volume tells the letter case")
    sample.git("commit", "-q", "--allow-empty", "-m", "mine")
    [line] = others.work_in(other)
    assert "holds 1 commit(s)" in line


# --------------------------------------------------------------------------- #
# What git left behind, after a merge by hand or in the main checkout
# --------------------------------------------------------------------------- #

# How the library is left behind, and why the reader says so. A setting may hide it from git's status, or keep git's
# update from it.
LEFT = {
    "another version": "version",
    "another version that a setting hides": "version",
    "another version that a setting holds back": "version",
    "another version of its own submodule": "version",
    "another address": "version",
    "its own submodule alone": "below",
    "its own submodule at another address": "version",
    "both at another address": "version",
}


@pytest.mark.parametrize("how", LEFT)
def test_the_commands_bring_what_a_merge_left_behind_to_what_is_recorded(
    others: Any, library: Library, how: str
) -> None:
    if "hides" in how:
        library.git("config", f"submodule.{LIBRARY}.ignore", "all")
    if "holds back" in how:
        library.git("config", f"submodule.{LIBRARY}.update", "none")
    if how == "its own submodule alone":
        library.git("fetch", "-q", "origin", "second", cwd=library.inside / "dep")
        library.git("checkout", "-q", "FETCH_HEAD", cwd=library.inside / "dep")
    elif how in ("its own submodule at another address", "both at another address"):
        other, holder = library.root / "nested-elsewhere.git", library.repository
        library.git("clone", "-q", "--bare", str(library.nested), str(other))
        files: dict[str, str | Recorded | None] = {}
        if how == "both at another address":
            holder = library.root / "elsewhere.git"
            files[".gitmodules"] = library.declared().replace("library.git", holder.name)
        dep = Recorded(commit_on(other, SAMPLE_BASE, {"dep.py": "there alone\n"}))
        declared = library.declared(holder).replace("nested.git", other.name)
        files[LIBRARY] = Recorded(commit_on(holder, SAMPLE_BASE, {".gitmodules": declared, "dep": dep}))
        library.base(files)
        library.merge()
    else:
        library.base_takes(how.partition(" that")[0])
        library.merge()
    assert _why(others, library.work) == [(LIBRARY, LIBRARY, LEFT[how])]
    if how == "its own submodule alone":
        # Its version is no file to commit, once it is known to be left behind.
        assert others.work_in(library.inside, versions=False) == [] != others.work_in(library.inside)
    found = _to_recorded(others, library.work)
    assert found.guarded and not found.facts
    _run(library.work, found.commands)
    assert library.status() == "" and others.behind(library.work, gone=True) == []


@pytest.mark.parametrize(
    ("how", "left"),
    [
        ("a version without its own submodule", [(LIBRARY, LIBRARY, "version")]),
        ("a fork at its place", [(LIBRARY, LIBRARY, "replaced")]),
        ("renamed", [(MOVED, LIBRARY, "moved")]),
        ("renamed, at another address", [(MOVED, LIBRARY, "moved")]),
        ("removed", [(None, LIBRARY, "gone")]),
    ],
)
def test_one_left_behind_that_does_not_keep_its_place_gets_no_command(
    others: Any, library: Library, how: str, left: list[tuple[str | None, str, str]]
) -> None:
    """Once the user brought the folders in line, nothing is left to say; git needs more than its two commands for one whose
    address changed too."""
    library.base_takes(how)
    library.merge()
    assert _why(others, library.work) == left
    found = _to_recorded(others, library.work)
    assert found.facts and found.commands == [] and found.lacking == []
    # In the main checkout, a folder that nothing records any more is an untracked file like another.
    assert (others.behind(library.work) == []) is (how == "removed")
    if how == "renamed, at another address":
        return
    shutil.rmtree(library.inside)
    library.git("restore", ".")
    library.git("submodule", "--quiet", "sync", "--recursive")
    library.fill()
    assert library.status() == "" and others.behind(library.work, gone=True) == []


def test_the_former_folder_of_one_filled_at_its_new_place_is_told(others: Any, library: Library) -> None:
    """Its repository answers for the new folder now: what is not committed in the former one is not known."""
    library.base_takes("renamed")
    library.merge()
    library.fill(MOVED)
    write_files(library.work, {f"{MOVED}/theirs.txt": "not in the former folder\n"})
    assert _why(others, library.work) == [(None, LIBRARY, "gone")]
    [line] = others.work_in(library.inside)
    assert "can no longer tell" in line and "theirs.txt" not in line


def test_a_former_folder_whose_new_version_cannot_be_had_gets_no_command(others: Any, library: Library) -> None:
    """The base moved the submodule, with a version that was never pushed: a clone at the new place would fail."""
    moved = library.declared().replace(f"path = {LIBRARY}", f"path = {MOVED}")
    library.base({LIBRARY: None, ".gitmodules": moved, MOVED: Recorded("1" * 40)})
    library.merge()
    assert _why(others, library.work) == [(MOVED, LIBRARY, "moved")]
    assert _to_recorded(others, library.work) == others.Run([], False, [], True, [])


@pytest.mark.parametrize("where", ["the submodule", "its own submodule"])
@pytest.mark.parametrize("merged", [False, True], ids=["to merge", "merged by hand"])
def test_an_ignored_file_that_the_new_version_tracks_stops_the_commands(
    others: Any, library: Library, where: str, merged: bool
) -> None:
    """Git names it, and nothing is replaced; once it is put aside, the same commands go to their end."""
    mine = library.inside / ("mine.log" if where == "the submodule" else "dep/mine.log")
    if where == "the submodule":
        new = library.version({"mine.log": "theirs\n"})
    else:
        new = library.version({"dep": Recorded(commit_on(library.nested, SAMPLE_BASE, {"mine.log": "theirs\n"}))})
    commit = library.base({LIBRARY: new})
    # Set so, git's checkout goes on to the submodules below by itself, and refuses nothing there.
    library.git("config", "submodule.recurse", "true")
    before = mine.read_text()
    if merged:
        library.merge()
        found = _to_recorded(others, library.work)
    else:
        found = others.by_hand(library.work, commit)
        library.merge()
    assert found.guarded
    assert "mine.log" in _run(library.work, found.commands, stops=True) and mine.read_text() == before
    mine.unlink()
    _run(library.work, found.commands)
    assert mine.read_text() == "theirs\n"


def test_a_worktree_of_a_submodule_is_no_folder_left_behind(others: Any, library: Library) -> None:
    """The user made it, inside the task's worktree: it is an untracked folder like another."""
    library.git("worktree", "add", "-q", "--detach", "../lib-fix", cwd=library.inside)
    assert others.behind(library.work, gone=True) == []


def test_the_folder_left_inside_a_submodule_at_its_version_is_told(others: Any, library: Library) -> None:
    """The library was updated by hand, and git left there the one that it holds no more."""
    library.base_takes("a version without its own submodule")
    library.merge()
    library.fill()
    assert _why(others, library.work) == [(None, NESTED, "gone")]


def test_a_folder_that_also_holds_files_of_the_project_is_told(others: Any, library: Library) -> None:
    """The base removed the library, and has a file of its own in its folder: what the library left is beside it."""
    library.base({LIBRARY: None, ".gitmodules": None, f"{LIBRARY}/README": "plain\n"})
    # Git refuses to merge over the folder: it is put aside meanwhile, then brought back.
    library.inside.rename(library.root / "aside")
    library.merge()
    shutil.copytree(library.root / "aside", library.inside, dirs_exist_ok=True)
    assert _why(others, library.work) == [(None, LIBRARY, "gone"), (None, NESTED, "gone")]


def test_a_merge_filled_in_then_undone_is_told(others: Any, library: Library) -> None:
    """The base moved the library: git gave its repository to the new place, and its status fails in the project once that
    one is deleted. Its own update puts it right, when it comes before that deletion."""
    before = library.git("rev-parse", "HEAD")
    moved = library.declared().replace(f"path = {LIBRARY}", f"path = {MOVED}")
    library.base({LIBRARY: None, ".gitmodules": moved, MOVED: Recorded(library.head())})
    library.merge()
    library.fill()
    library.git("reset", "-q", "--hard", before)
    assert _why(others, library.work) == [
        (LIBRARY, LIBRARY, "misled"),
        (NESTED, NESTED, "misled"),
        (None, MOVED, "gone"),
    ]
    assert _to_recorded(others, library.work).facts
    library.fill(LIBRARY)
    shutil.rmtree(library.work / "vendor")
    assert library.status() == ""
    assert library.git("rev-parse", "--show-toplevel", cwd=library.inside) == str(library.inside)


def test_a_submodule_that_comes_back_is_not_said_to_be_gone(others: Any, library: Library) -> None:
    """The base went back to a version that holds it, and its folder is still there, untracked meanwhile."""
    old = Recorded(library.head())
    library.base_takes("a version without its own submodule")
    library.merge()
    library.fill()
    library.base({LIBRARY: old})
    library.merge()
    assert _why(others, library.work) == [(LIBRARY, LIBRARY, "version")]
    _run(library.work, _to_recorded(others, library.work).commands)
    assert library.status() == ""


def test_another_submodule_in_a_former_folder_is_not_taken_for_the_one_that_moved(
    others: Any, library: Library
) -> None:
    """It is at its version, and the one that moved is empty at its new place, which is the project's to fill."""
    declared = library.declared().replace(f"path = {LIBRARY}", f"path = {MOVED}")
    fork = f'[submodule "fork"]\n\tpath = {LIBRARY}\n\turl = {library.address("fork.git")}\n'
    at = Recorded(library.git("rev-parse", SAMPLE_BASE, cwd=library.root / "fork.git"))
    library.base({".gitmodules": declared + fork, MOVED: Recorded(library.head()), LIBRARY: at})
    library.merge()
    shutil.rmtree(library.inside)
    library.fill(LIBRARY)
    assert others.behind(library.work, gone=True) == []


def test_the_addresses_below_are_read_from_the_corrected_one(others: Any, library: Library) -> None:
    """The library moved to another host, with a submodule at a relative address, whose new version is there alone."""
    declared = library.declared(library.repository).replace(library.address("nested.git"), "../nested.git")
    library.base({LIBRARY: library.version({".gitmodules": declared})})
    library.merge()
    library.fill()
    host = library.root / "host"
    host.mkdir()
    for each in (library.repository, library.nested):
        each.rename(host / each.name)
    dep = Recorded(commit_on(host / "nested.git", SAMPLE_BASE, {"dep.py": "there alone\n"}))
    moved = library.declared().replace("library.git", "host/library.git")
    new = Recorded(commit_on(host / "library.git", SAMPLE_BASE, {"dep": dep}))
    library.base({".gitmodules": moved, LIBRARY: new})
    library.merge()
    found = _to_recorded(others, library.work)
    assert found.lacking == []
    _run(library.work, found.commands)
    assert library.status() == ""


@pytest.mark.parametrize("merged", [False, True], ids=["to merge", "merged by hand"])
def test_a_missing_version_is_told_beside_a_submodule_that_goes(others: Any, library: Library, merged: bool) -> None:
    """And nothing is to run while it is missing."""
    library.base_takes("one more")
    library.merge()
    library.fill()
    left = f'[submodule "more"]\n\tpath = more\n\turl = {library.address("library.git")}\n'
    commit = library.base({".gitmodules": left, LIBRARY: None, "more": Recorded("1" * 40)})
    if merged:
        library.merge()
    found = _to_recorded(others, library.work) if merged else others.by_hand(library.work, commit)
    [(inside, version, _)] = found.lacking
    assert (inside, version) == (library.work / "more", "1" * 40)
    assert found.facts and found.commands == []


def test_a_folder_whose_repository_is_gone_hides_no_other(others: Any, library: Library) -> None:
    """The user deleted by hand the repository that git kept for it."""
    library.base_takes("removed")
    library.merge()
    write_files(library.work, {"stale/file.txt": "1\n", "stale/.git": f"gitdir: {library.root}/nowhere\n"})
    assert _why(others, library.work) == [(None, LIBRARY, "gone")]


def test_a_submodule_in_conflict_is_apart(others: Any, library: Library) -> None:
    """The task and the base both moved it, and the merge by hand is not finished: no side is the recorded one."""
    library.git(
        "fetch", "-q", "origin", library.version({"mine.py": "mine\n"}, branch="mine").commit, cwd=library.inside
    )
    library.git("checkout", "-q", "FETCH_HEAD", cwd=library.inside)
    library.git("commit", "-q", "-a", "-m", "take it")
    library.base_takes("another version")
    library.fetch()
    merged = subprocess.run(["git", "merge", "-q", HERE], cwd=library.work, check=False, capture_output=True)
    assert merged.returncode == 1
    assert others.in_conflict(library.work) == [LIBRARY] and others.behind(library.work, gone=True) == []


def test_a_submodule_at_its_version_with_files_is_not_left_behind(others: Any, library: Library) -> None:
    """Files that a setting ignores: the gate may run on the version that is there."""
    import harness_submodule  # type: ignore[import-not-found]

    library.git("config", f"submodule.{LIBRARY}.ignore", "dirty")
    write_files(library.inside, {"mine.txt": "mine\n"})
    assert others.behind(library.work) == [] and harness_submodule.changed_files(library.work) == []
