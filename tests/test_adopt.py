"""``adopt.py``: what it leaves in a project that already lives, all that it refuses, and the way back.

The project is a sample with a process of its own (``SAMPLE_LIVED``), in which the line that a person types has added
the harness, from a local origin: a stand-in of a few files, for the script that runs is this harness's, in this process,
with GitHub, the environment and the terminal replaced. One test runs the line as it is typed, with the whole harness, in
a terminal of its own.
"""

from __future__ import annotations

import ast
import io
import json
import os
import pty
import re
import shlex
import shutil
import subprocess
import sys
import tokenize
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._adoption import BRANCH, LABELS, RIGHTS, Adoption, adoption_state
from SPHarness.tests._fake_github import FakeGitHub, Program
from SPHarness.tests._in_process import Machine
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_LIVED,
    Recorded,
    commit_on,
    write_files,
)
from SPHarness.tests.conftest import NO_PIP, FakeClaude, write_harness_python, write_own_python

COMMAND = "python3 SPHarness/scripts/adopt.py"
MARK = "SPHarness skeleton:"
GOES_ON = "The adoption goes on with /sph-adopt, in a session here"
IDEA = ".github/ISSUE_TEMPLATE/idea.yml"
SKELETONS = {
    "docs/project/context.md",
    "docs/project/rules.md",
    "docs/product/principles.md",
    ".sph/settings.json",
    "AGENTS.md",
    "scripts/project/verify.sh",
}
UNDO = "To give up, and remove all that the line added:"
GIVE_UP = 'To give the adoption up: SPHarness/docs/install.md, "Give an adoption up".'


class Cut(Exception):
    """The run is killed there."""


# From the name of a state of ``_adoption.py`` to a copy of it.
Make = Callable[[str], Adoption]


@pytest.fixture
def make(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str], machine: Machine) -> Make:
    return lambda name: adoption_state(name, tmp_path / "sample", monkeypatch, capfd)


@pytest.fixture
def bare(make: Make) -> Adoption:
    return make("bare")


@pytest.fixture
def with_lib(make: Make) -> Adoption:
    """The project before the line, with another submodule, ``lib``."""
    return make("lib")


@pytest.fixture
def adoption(make: Make) -> Adoption:
    """The project once the line has added the harness."""
    return make("added")


@pytest.fixture
def adopted(make: Make) -> Adoption:
    """The project on the branch of its adoption, after a whole run."""
    return make("adopted")


def _of(state: str, said: list[str]) -> list[str]:
    """The lines of ``state`` (``missing``, ``left``…), without it."""
    return [line.removeprefix(f"{state}: ") for line in said if line.startswith(f"{state}: ")]


def _things(state: str, said: list[str]) -> list[str]:
    return [line.split(" — ")[0] for line in _of(state, said)]


def _commands(said: list[str]) -> list[str]:
    """The commands of the undo, as printed."""
    return [line.strip() for line in said[said.index(UNDO) + 1 :]]


# --------------------------------------------------------------------------- #
# The adoption
# --------------------------------------------------------------------------- #


def test_a_project_that_lives_is_adopted(adoption: Adoption) -> None:
    import sync_project  # type: ignore[import-not-found]

    before = adoption.git("rev-parse", "HEAD")
    said, _ = adoption.run()

    assert adoption.git("branch", "--show-current") == BRANCH
    assert adoption.git("rev-parse", "HEAD^") == before == adoption.git("rev-parse", SAMPLE_BASE)
    given = set(sync_project.written_paths(HARNESS_INSTALL)) - {RIGHTS}
    assert adoption.committed() == {"SPHarness", ".gitmodules", "CLAUDE.md", *given, *SKELETONS}
    assert adoption.git("ls-tree", "HEAD", "SPHarness").startswith("160000 commit ")
    key = "submodule.SPHarness.fetchRecurseSubmodules"
    assert adoption.git("config", "--blob", "HEAD:.gitmodules", key) == "false"
    assert adoption.status() == [f" M {RIGHTS}"]

    files = {path: text.decode() for path, text in adoption.files().items()}
    changed = {path for path, text in SAMPLE_LIVED.items() if files[path] != text}
    assert changed == {".gitignore", RIGHTS, "CLAUDE.md"}
    assert files[".gitignore"].startswith(SAMPLE_LIVED[".gitignore"])
    assert files["CLAUDE.md"] == SAMPLE_LIVED["CLAUDE.md"] + "\n@AGENTS.md\n"
    old, new = json.loads(SAMPLE_LIVED[RIGHTS]), json.loads(files[RIGHTS])
    assert new["permissions"]["deny"] == old["permissions"]["deny"]
    assert new["permissions"]["allow"][0] == "Bash(make check:*)" and new["hooks"]["Stop"][0] == old["hooks"]["Stop"][0]

    assert sorted(adoption.github.labels) == sorted(["bug", "scale:epic", *LABELS])
    assert adoption.git("ls-remote", "--heads", "origin").splitlines() == [f"{before}\trefs/heads/{SAMPLE_BASE}"]
    assert {*SKELETONS} <= set(_of("written", said)) and {"CLAUDE.md", ".gitmodules"} <= set(_of("updated", said))
    assert _of("branch", said) == [f"{BRANCH}, cut from {SAMPLE_BASE} at {before[:7]} (a project that lives)"]
    assert _things("not committed", said) == [RIGHTS]


def test_only_the_skeletons_are_missing(adoption: Adoption) -> None:
    """And the project's own form that declares no lane. The project check has the last word."""
    said, _ = adoption.run(check=True)
    assert set(_things("missing", said)) == {*SKELETONS, IDEA}
    assert said[-1] == f"{len(SKELETONS) + 1} missing"


def test_a_second_run_changes_nothing(adopted: Adoption) -> None:
    before = adopted.state()
    said, _ = adopted.run(answer=None)
    assert (adopted.asked, adopted.state()) == (0, before)
    assert {line.split(": ")[0] for line in said} & {"written", "updated", "committed", "created"} == set()
    assert _things("not committed", said) == [RIGHTS]

    adopted.put("docs/project/context.md", "# Ours\n\nHalf written.\n")
    before = adopted.state()
    adopted.run(answer=None)
    assert adopted.state() == before


STEPS = ("_build", "_cut", "_keep_fetches", "_sync", "_labels", "_skeletons", "_entry_files", "_commit")


def test_a_run_cut_in_the_middle_is_finished(adoption: Adoption, monkeypatch: pytest.MonkeyPatch) -> None:
    """Each run is killed right after one step, then the next one, one step later, goes on from what it left."""
    for step in STEPS:
        real = getattr(adoption.script, step)

        def cut(*args: Any, real: Callable[..., None] = real) -> None:
            real(*args)
            raise Cut

        with monkeypatch.context() as patch, pytest.raises(Cut):
            patch.setattr(adoption.script, step, cut)
            adoption.run()
    adoption.run()
    assert adoption.git("log", "--format=%s", f"{SAMPLE_BASE}..{BRANCH}") == "Add the harness"
    assert SKELETONS | {"SPHarness", ".gitmodules", "CLAUDE.md", ".gitignore"} <= adoption.committed()
    assert adoption.status() == [f" M {RIGHTS}"]
    assert set(LABELS) <= set(adoption.github.labels)


def _wants_a_type(adoption: Adoption) -> Path:
    """A hook of the project that refuses the message of the script."""
    hook = adoption.root / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\ngrep -q "^chore: " "$1" || { echo "a type is missing" >&2; exit 1; }\n')
    hook.chmod(0o755)
    return hook


def test_a_commit_that_a_hook_refuses_is_made_by_hand(adoption: Adoption) -> None:
    _wants_a_type(adoption)
    _, said = adoption.run(code=1)
    assert "a type is missing" in said[0]
    assert said[-1] == GIVE_UP
    [add, commit] = [line.strip() for line in said if line.startswith("  git ")]
    assert RIGHTS not in add + commit

    adoption.shell(f"{add}\n{commit.replace(shlex.quote('Add the harness'), shlex.quote('chore: the harness'))}")
    assert adoption.git("log", "-1", "--format=%s") == "chore: the harness"
    before = adoption.state()
    said, _ = adoption.run(answer=None)
    assert adoption.state() == before
    assert adoption.status() == [f" M {RIGHTS}"]


def test_a_label_that_cannot_be_made_stops_nothing(adoption: Adoption) -> None:
    adoption.github.refuse = {"label create"}
    said, warned = adoption.run(check=True)
    assert [line for line in warned if line.startswith("warning: the label kind:bug")]
    assert set(_things("missing", said)) == {*SKELETONS, IDEA, *(f"label {name}" for name in LABELS)}


# --------------------------------------------------------------------------- #
# The refusals
# --------------------------------------------------------------------------- #


def _gh_answers(code: int, said: str) -> Callable[[Adoption], None]:
    def change(adoption: Adoption) -> None:
        adoption.github.answers = {"repo view": [(code, "", said)]}

    return change


def _untracked(adoption: Adoption) -> None:
    adoption.put("notes.txt", "mine\n")


def _taken_name(adoption: Adoption) -> None:
    adoption.git("reset", "-q", "--soft", "HEAD")
    adoption.put(".github/workflows/sph-harness.yml", "name: ours\n")
    adoption.git("add", ".github")
    adoption.git("commit", "-q", "-m", "ours", "--", ".github")


def _no_gh(adoption: Adoption) -> None:
    adoption.github.answers = {"repo view": [FileNotFoundError(2, "No such file or directory", "gh")]}


def _as_it_is(_adoption: Adoption) -> None:
    """The project lacks nothing: it is the machine that does."""


NO_CLAUDE = "the claude command is missing: install it: curl -fsSL https://claude.ai/install.sh | bash"


@pytest.mark.parametrize(
    ("change", "claude", "causes"),
    [
        (_gh_answers(4, "To get started with GitHub CLI, please run:  gh auth login"), "", ["gh is not logged in"]),
        (_gh_answers(1, "no git remotes found"), "", ["gh finds no repository of this project"]),
        (_untracked, "", ["the tree is not clean: notes.txt"]),
        (_taken_name, "", [".github/workflows/sph-harness.yml: the harness writes a file of this name"]),
        (_as_it_is, "absent", [NO_CLAUDE]),
        (_as_it_is, "logged out", ["the claude command is not logged in: run: claude auth login"]),
        (_no_gh, "absent", ["gh cannot be started", NO_CLAUDE]),
    ],
    ids=["no-login", "no-repository", "not-clean", "sync", "no-claude", "claude-logged-out", "no-gh-no-claude"],
)
def test_a_refusal_changes_nothing(
    adoption: Adoption,
    fake_claude: FakeClaude,
    change: Callable[[Adoption], None],
    claude: str,
    causes: list[str],
) -> None:
    change(adoption)
    if claude == "absent":
        fake_claude.absent()
    elif claude:
        fake_claude.auth({"loggedIn": False})
    said = adoption.refused()
    errors = _of("error", said)
    assert len(errors) == len(causes) and all(error.startswith(c) for error, c in zip(errors, causes, strict=True))
    assert adoption.asked == 0
    assert UNDO in said and GIVE_UP not in said
    assert any(COMMAND in line for line in said)


def test_a_claude_whose_answer_cannot_be_read_stops_nothing(adoption: Adoption, fake_claude: FakeClaude) -> None:
    fake_claude.auth("no JSON")
    adoption.refused(answer="n")
    assert adoption.asked == 1


def _printed(said: list[str], after: str) -> str:
    """The commands printed under the line that starts with ``after``, the run of the script left out."""
    start = next(i for i, line in enumerate(said) if line.startswith(after)) + 1
    end = next((i for i, line in enumerate(said[start:], start) if not line.startswith("  ")), len(said))
    return "\n".join(line.strip().removesuffix(COMMAND).removesuffix(" && ") for line in said[start:end])


@pytest.mark.parametrize(
    ("way", "read", "again", "other", "rendered"),
    [
        ("go on", False, False, False, False),
        ("go on", True, True, False, False),
        ("go on", False, True, True, False),
        ("go on", False, False, False, True),
        ("start another one", False, False, False, False),
        ("start another one", False, True, False, False),
        ("start another one", True, False, False, False),
        ("start another one", False, False, False, True),
        ("start another one", True, True, False, True),
    ],
)
def test_an_adoption_started_on_its_branch(
    make: Make, way: str, read: bool, again: bool, other: bool, rendered: bool
) -> None:
    """Back on the branch of the project, each of the two ways that the refusal prints works: with the rights ``read``
    and committed, or left as a run leaves them, which git carries along; when the line was typed ``again``; beside an
    ``other`` submodule; once the agents were ``rendered``, which only the harness's part of ``.gitignore`` hides.
    Deleting the branch loses what was written there: it says so."""
    bare = make("lib" if other else "adopted")
    if other:
        bare.add()
        bare.run()
    if read:
        bare.commit("the rights, read")
    if rendered:
        bare.put(".claude/agents/sph-x.md", "An agent.\n")
        bare.put(".claude/settings.local.json", "{}\n")
        bare.put(".sph/python/cpython/bin/python3", "the harness's own\n")
    bare.git("switch", "-q", SAMPLE_BASE)
    if again:
        bare.add()
    said = bare.refused()
    stashes = [line for line in said if "git stash" in line]
    assert len(stashes) == (rendered or not read)
    assert not [line for line in stashes if "SPHarness" in line or ".sph/python" in line]
    assert f"the branch {BRANCH} exists" in said[0]
    assert UNDO not in said
    [deletion] = [line for line in said if line.startswith("To start another one")]
    assert "loses" in deletion and "Give an adoption up" in deletion

    bare.shell(_printed(said, f"To {way}"))
    bare.run()
    assert bare.git("branch", "--show-current") == BRANCH
    assert bare.git("log", "--format=%s", f"{SAMPLE_BASE}..{BRANCH}").splitlines() == (
        ["the rights, read", "Add the harness"] if read and way == "go on" else ["Add the harness"]
    )


@pytest.mark.parametrize("way", ["go on", "start another one"])
def test_an_adoption_that_stopped_before_its_commit(adoption: Adoption, way: str) -> None:
    """Git carries all that the run wrote back to the branch of the project: each way that is printed still works."""
    hook = _wants_a_type(adoption)
    adoption.run(code=1)
    hook.unlink()
    adoption.git("switch", "-q", SAMPLE_BASE)
    said = adoption.refused()
    adoption.shell(_printed(said, f"To {way}"))
    adoption.run()
    assert SKELETONS | {"SPHarness", "CLAUDE.md", ".gitignore"} <= adoption.committed()
    assert adoption.status() == [f" M {RIGHTS}"]


def _claude_elsewhere(adoption: Adoption) -> None:
    (adoption.root / ".claude").rename(adoption.root / "tools")
    (adoption.root / ".claude").symlink_to("tools")


def _rights_elsewhere(adoption: Adoption) -> None:
    (adoption.root / RIGHTS).rename(adoption.root / "rights.json")
    (adoption.root / RIGHTS).symlink_to("../rights.json")


def _ignore_elsewhere(adoption: Adoption) -> None:
    (adoption.root / ".gitignore").rename(adoption.root / "ignored.txt")
    (adoption.root / ".gitignore").symlink_to("ignored.txt")


def _docs_a_submodule(adoption: Adoption) -> None:
    adoption.shell(f"git submodule add file://{adoption.harness.origin} docs")


@pytest.mark.parametrize(
    ("change", "named"),
    [
        (_claude_elsewhere, ".claude"),
        (_rights_elsewhere, RIGHTS),
        (_ignore_elsewhere, ".gitignore"),
        (_docs_a_submodule, "docs"),
    ],
    ids=["linked-directory", "linked-settings", "linked-gitignore", "submodule"],
)
def test_a_place_that_git_cannot_commit_is_refused(
    bare: Adoption, change: Callable[[Adoption], None], named: str
) -> None:
    """Before the question: the run would else end on an error after its commit, each time."""
    change(bare)
    bare.commit()
    bare.add()
    said = bare.refused()
    assert (bare.asked, len(_of("error", said))) == (0, 1)
    assert said[0].startswith(f"error: {named}: it is a ")


def test_a_file_in_the_way_is_moved_and_committed_alone(adoption: Adoption) -> None:
    """The command that is printed, with the new path named, leaves the harness staged, and the script goes on."""
    _taken_name(adoption)
    said = adoption.refused()
    [command] = [line.strip() for line in said if line.startswith("  git add --all")]
    (adoption.root / ".github/workflows/sph-harness.yml").rename(adoption.root / ".github/workflows/ours.yml")
    adoption.shell(command.replace(" &&", " .github/workflows/ours.yml &&") + " .github/workflows/ours.yml")
    # The two paths, which git shows as one move, and nothing of the harness.
    assert adoption.committed() == {".github/workflows/ours.yml"}
    adoption.run()
    assert "SPHarness" in adoption.committed()


@pytest.mark.parametrize("answer", ["", "yep", None])
def test_without_a_yes_nothing_changes(adoption: Adoption, answer: str | None) -> None:
    said = adoption.refused(answer)
    assert adoption.asked == (answer is not None)
    assert len(_of("error", said)) == 1 and UNDO in said


@pytest.mark.parametrize("elsewhere", [False, True], ids=["pushed-as-printed", "pushed-from-elsewhere"])
def test_commits_that_github_lacks_are_refused(adoption: Adoption, elsewhere: bool) -> None:
    """Pushed as printed, or from another computer that this one has not heard of, they start it."""
    adoption.unpushed = True
    adoption.git("commit", "-q", "--allow-empty", "-m", "mine alone", "--only")
    said = adoption.refused()
    [error] = _of("error", said)
    assert "mine alone" in error and adoption.asked == 0
    commands = [line.strip() for line in said if line.startswith("  git push ")]
    assert commands == [f"git push -u origin {SAMPLE_BASE}"]

    origin = adoption.sample.origin
    away = origin.rename(origin.with_suffix(".away"))
    assert "is not known" in _of("error", adoption.refused())[0]
    away.rename(origin)
    # A branch that had them, and that GitHub has deleted since: what is known of it here stays.
    adoption.git("push", "-q", "origin", "HEAD:refs/heads/gone")
    adoption.git("fetch", "-q", "origin")
    adoption.sample.git("branch", "-q", "-D", "gone", cwd=origin)
    known = adoption.git("for-each-ref")
    assert "refs/remotes/origin/gone" in known
    assert "mine alone" in _of("error", adoption.run(code=2)[1])[0]
    assert adoption.git("for-each-ref") == known

    if elsewhere:
        # Under a commit that is not known here.
        adoption.sample.git("fetch", "-q", str(adoption.root), "HEAD:refs/heads/held", cwd=origin)
        adoption.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, "held")
        adoption.refused(answer="n")
        assert adoption.git("for-each-ref") == known
    else:
        adoption.shell(commands[0])
    adoption.run()
    assert adoption.git("branch", "--show-current") == BRANCH


@pytest.mark.parametrize("change", [None, _untracked], ids=["clean", "not-clean"])
def test_a_branch_that_has_diverged_is_refused(adoption: Adoption, change: Callable[[Adoption], None] | None) -> None:
    """What each side has is said, and no command that GitHub, or the way the project works, could refuse. Followed from
    top to bottom, the two sides brought together by hand, it leads to an adoption that starts."""
    adoption.unpushed = True
    adoption.git("commit", "-q", "--allow-empty", "-m", "mine alone", "--only")
    adoption.sample.push_from_elsewhere({"theirs.txt": "theirs\n"}, SAMPLE_BASE)
    if change is not None:
        change(adoption)
    said = adoption.refused()
    errors = _of("error", said)
    assert len(errors) == (1 if change is None else 2)
    assert "mine alone" in errors[-1] and "someone else's" in errors[-1]
    assert not [line for line in said if re.search(r"git (push|pull|merge|rebase)\b", line)]
    assert not [line for line in said if line.startswith("Then run:")]
    [undo] = [line for line in said if "git submodule deinit" in line]
    [again] = [line for line in said if "git submodule add" in line]
    assert said.index(undo) < said.index(again)

    adoption.shell(undo)
    assert adoption.status() == ([] if change is None else ["?? notes.txt"])
    if change is not None:
        adoption.commit()
    adoption.git("fetch", "-q", "origin")
    adoption.git("merge", "-q", "--no-edit", f"origin/{SAMPLE_BASE}")
    adoption.git("push", "-q", "origin", "HEAD")
    adoption.shell(again.strip().removesuffix(f" && {COMMAND}"))
    adoption.run()
    assert adoption.git("branch", "--show-current") == BRANCH


def test_every_cause_is_said_at_once(adoption: Adoption) -> None:
    _untracked(adoption)
    _gh_answers(4, "log in")(adoption)
    said = adoption.refused(None)
    assert len(_of("error", said)) == 3
    # A stash or a commit made before the undo would take the harness too: the line is typed again.
    assert any(line.startswith("  git submodule add -b release ") and line.endswith(COMMAND) for line in said)


@pytest.mark.parametrize("plain", [False, True], ids=["submodule", "plain-files"])
def test_a_project_that_has_the_harness_is_never_told_to_remove_it(bare: Adoption, plain: bool) -> None:
    if plain:
        write_files(bare.root, {"SPHarness/VERSION": "1\n"})
    else:
        bare.add()
    bare.commit()
    said = bare.refused()
    assert "the last commit already holds the harness" in said[0]
    assert UNDO not in said and GIVE_UP not in said


def test_a_harness_that_is_no_submodule_is_refused(bare: Adoption) -> None:
    bare.put("SPHarness/VERSION", "1\n")
    said = bare.refused()
    assert "is no submodule" in said[0]
    assert UNDO not in said


@pytest.mark.parametrize("place", ["subdirectory", "worktree"])
def test_the_line_typed_at_another_place(bare: Adoption, monkeypatch: pytest.MonkeyPatch, place: str) -> None:
    """It says where to type it, with no Python downloaded there, and the undo of what it did there works."""
    where = bare.root / "src" if place == "subdirectory" else bare.sample.root / "wt"
    if place == "worktree":
        bare.git("worktree", "add", "-q", "-b", "feature", str(where))
    top = bare.root if place == "subdirectory" else where
    bare.sample.git(*shlex.split(bare.line)[1:], cwd=where)
    monkeypatch.setattr(bare.script, "REPO_ROOT", where)
    said = bare.refused()
    assert str(bare.root) in said[0] and bare.gone_on == 0
    subprocess.run(["sh", "-ec", "\n".join(_commands(said))], cwd=where, check=True)
    assert bare.sample.git("status", "--porcelain", cwd=top).stdout == ""
    assert not (where / "SPHarness").exists()
    bare.add()


def test_a_repository_with_no_commit_is_refused(bare: Adoption) -> None:
    bare.git("update-ref", "-d", "HEAD")
    bare.git("rm", "-r", "-q", "--cached", ".")
    bare.add()
    _, said = bare.run(code=2)
    assert "no commit" in said[0]
    bare.shell("\n".join(_commands(said)))
    assert bare.git("ls-files") == "" and not (bare.root / "SPHarness").exists()


def test_a_change_of_ones_own_on_the_branch(adoption: Adoption) -> None:
    """Before the commit of the harness and after it: what to put aside, and never the undo."""
    adoption.git("switch", "-q", "-c", BRANCH)
    _untracked(adoption)
    said = adoption.refused()
    assert GIVE_UP in said
    [stash] = [line for line in said if line.startswith("  git stash")]
    adoption.shell(stash)
    adoption.run()
    _untracked(adoption)
    assert GIVE_UP not in adoption.refused()


def _commit_in_lib(bare: Adoption) -> None:
    """With a way of its own to update, which ``git submodule update`` alone would obey."""
    bare.git("config", "submodule.lib.update", "merge")
    bare.put("lib/mine.txt", "mine\n")
    bare.shell("git -C lib add mine.txt && git -C lib commit -q -m mine")


def _edit_in_lib(bare: Adoption) -> None:
    bare.put("lib/built.txt", "a product\n")


def _lib_behind(bare: Adoption) -> None:
    """The project was pulled, and its submodules were not updated: ``lib`` does not know the recorded commit."""
    newer = bare.harness.version({"newer.txt": "newer\n"})
    bare.git("update-index", "--cacheinfo", f"160000,{newer},lib")
    bare.git("commit", "-q", "-m", "move lib")


def _lib_removed(bare: Adoption) -> None:
    shutil.rmtree(bare.root / "lib")


def _lib_staged_as_removed(bare: Adoption) -> None:
    bare.git("rm", "-q", "--cached", "lib")


def _lib_behind_and_a_stash_shown(bare: Adoption) -> None:
    """``git status`` then says a line of its own before those of the files."""
    bare.git("config", "status.showStash", "true")
    bare.put("README.md", "Another.\n")
    bare.git("add", "README.md")
    bare.git("stash", "push", "-q")
    _lib_behind(bare)


def _lib_replaced(bare: Adoption) -> None:
    _lib_removed(bare)
    bare.put("lib", "mine\n")


def _nested_in_lib(bare: Adoption) -> None:
    """``lib`` has a submodule of its own, ``sub``."""
    declared = f'[submodule "sub"]\n\tpath = sub\n\turl = file://{bare.harness.origin}\n'
    sub = Recorded(bare.git("-C", "lib", "rev-parse", "HEAD"))
    newer = commit_on(bare.harness.origin, SAMPLE_BASE, {".gitmodules": declared, "sub": sub})
    bare.shell(f"git -C lib fetch -q && git -C lib checkout -q {newer} && git -C lib submodule --quiet update --init")
    bare.git("commit", "-q", "-m", "move lib", "--", "lib")
    assert (bare.root / "lib/sub/.git").exists()


def _edit_nested_in_lib(bare: Adoption) -> None:
    _nested_in_lib(bare)
    bare.put("lib/sub/built.txt", "a product\n")


def _undeclared(bare: Adoption) -> None:
    """The project holds ``lib``, and ``.gitmodules`` says nothing of it: ``git submodule update`` does not know it."""
    bare.git("config", "-f", ".gitmodules", "--remove-section", "submodule.lib")
    bare.git("commit", "-q", "-m", "lib is not declared", "--", ".gitmodules")


def _undeclared_with_a_nested_one_and_behind(bare: Adoption) -> None:
    """The newer commit of ``lib`` moves its own submodule too."""
    _behind_one_that_moves_the_nested_one(bare)
    _undeclared(bare)


def _unregistered_and_commit_in_lib(bare: Adoption) -> None:
    """``lib`` was cloned and declared by hand: ``git submodule update`` alone passes it over."""
    _commit_in_lib(bare)
    bare.git("config", "--remove-section", "submodule.lib")


def _undeclared_nested_in_lib(bare: Adoption) -> None:
    """``lib`` holds a repository ``sub`` that its own ``.gitmodules`` does not declare."""
    bare.shell(
        f"git clone -q file://{bare.harness.origin} lib/sub && git -C lib add sub && git -C lib commit -q -m sub"
        " && git commit -q -m 'move lib' -- lib"
    )


def _undeclared_nested_and_commit(bare: Adoption) -> None:
    _undeclared_nested_in_lib(bare)
    bare.shell("git -C lib/sub commit -q --allow-empty -m mine")


def _nested_just_added(bare: Adoption) -> None:
    bare.shell(f"git -C lib submodule --quiet add file://{bare.harness.origin} sub")


def _commit_that_adds_a_nested_one(bare: Adoption) -> None:
    """The recorded commit of ``lib`` does not hold ``sub``."""
    bare.shell(f"git -C lib submodule --quiet add file://{bare.harness.origin} sub && git -C lib commit -q -m sub")


def _behind_one_that_moves_the_nested_one(bare: Adoption) -> None:
    _nested_in_lib(bare)
    moved = Recorded(bare.git("-C", "lib", "rev-parse", "HEAD"))
    newer = commit_on(bare.harness.origin, SAMPLE_BASE, {"sub": moved})
    bare.git("update-index", "--cacheinfo", f"160000,{newer},lib")
    bare.git("commit", "-q", "-m", "move lib")


def _behind_one_with_files_there(bare: Adoption) -> None:
    """The newer one holds the files of ``sub`` itself: git does not write them over a clone."""
    _nested_in_lib(bare)
    commit_on(bare.harness.origin, SAMPLE_BASE, {".gitmodules": None, "sub": None})
    newer = commit_on(bare.harness.origin, SAMPLE_BASE, {"sub/VERSION": "1\n"})
    bare.git("update-index", "--cacheinfo", f"160000,{newer},lib")
    bare.git("commit", "-q", "-m", "move lib")


def _behind_a_known_one_with_files_there(bare: Adoption) -> None:
    _behind_one_with_files_there(bare)
    bare.shell("git -C lib fetch -q")


def _behind_one_with_files_there_and_an_empty_directory(bare: Adoption) -> None:
    """With the removal of ``sub`` staged. Filled again, it would be in the way of the files."""
    _behind_one_with_files_there(bare)
    shutil.rmtree(bare.root / "lib/sub")
    bare.shell("git -C lib rm -q --cached sub && mkdir lib/sub")


def _behind_one_that_moves_an_undeclared_nested_one(bare: Adoption) -> None:
    """A recursive update passes over ``sub``."""
    _undeclared_nested_in_lib(bare)
    bare.shell("git -C lib/sub commit -q --allow-empty -m newer && git -C lib commit -q -m sub -- sub")
    bare.git("commit", "-q", "-m", "move lib", "--", "lib")
    bare.shell("git -C lib checkout -q HEAD^ && git -C lib/sub checkout -q HEAD^")


def _behind_with_an_edit_that_git_hides(bare: Adoption) -> None:
    """The newer commit changes the file that is edited: git refuses to update over it."""
    bare.git("config", "-f", ".gitmodules", "submodule.lib.ignore", "dirty")
    bare.git("add", ".gitmodules")
    newer = bare.harness.version({"VERSION": "2\n"})
    bare.git("update-index", "--cacheinfo", f"160000,{newer},lib")
    bare.git("commit", "-q", "-m", "move lib")
    bare.put("lib/VERSION", "mine\n")


KEEP, BACK, CHECKOUT = ["commit"], ["submodule update"], ["checkout"]


def _to_settle(bare: Adoption) -> dict[str, list[str]]:
    """What the script says of each submodule that makes the tree not clean, on the branch of the adoption."""
    script, root = bare.script, bare.root
    submodules = script._submodules(root)
    found = [path for path in script._foreign(root) if path in submodules]
    return {path: script._settle(root, path, submodules[path], alone=True) for path in found}


@pytest.mark.parametrize(
    ("change", "known", "printed", "followed"),
    [
        # The everyday ones, and two settings of git that the script must see through.
        (_edit_in_lib, True, ["stash"], ["stash"]),
        (_behind_with_an_edit_that_git_hides, True, ["stash", *BACK], ["stash", *BACK]),
        (_commit_in_lib, True, KEEP + BACK, KEEP),
        (_lib_behind_and_a_stash_shown, True, BACK, BACK),
        (_lib_removed, True, BACK, BACK),
        (lambda bare: None, False, KEEP, KEEP),
        # What reaches every branch of the advice.
        (_behind_one_with_files_there_and_an_empty_directory, True, ["mkdir", *BACK], ["mkdir", *BACK]),
        (_commit_that_adds_a_nested_one, True, KEEP + BACK, KEEP),
        (_undeclared_with_a_nested_one_and_behind, True, CHECKOUT, CHECKOUT),
        (_nested_just_added, True, ["rm", "stash"], ["rm", "stash"]),
        (_behind_a_known_one_with_files_there, True, BACK, BACK),
        (_lib_replaced, True, BACK, BACK),
        (_behind_one_that_moves_an_undeclared_nested_one, True, CHECKOUT, CHECKOUT),
        (_unregistered_and_commit_in_lib, True, KEEP + BACK, BACK),
        (_undeclared_nested_and_commit, True, CHECKOUT, CHECKOUT),
        (_edit_nested_in_lib, True, ["stash"], ["stash"]),
    ],
    ids=[
        *("edited", "edit-hidden", "commit-kept", "behind-and-a-stash-shown", "removed", "added"),
        *("nested-one-now-files-and-empty", "nested-one-kept", "undeclared-behind-with-a-nested-one", "nested-added"),
        *("nested-one-now-files-known", "replaced", "nested-undeclared-moved", "unregistered", "nested-undeclared"),
        "edited-in-a-nested-one",
    ],
)
def test_another_submodule_is_settled_as_printed(
    make: Make, change: Callable[[Adoption], None], known: bool, printed: list[str], followed: list[str]
) -> None:
    """The commands that are printed for the submodule ``lib``, run there, leave nothing to settle: to keep its new commit,
    or to go back to the one that the project records, which is the only way when that one is newer. ``known``: the last
    commit holds ``lib``. One case goes through the whole script, beside the harness that the line added."""
    bare = make("lib" if known else "bare")
    if not known:
        bare.add_lib()
    change(bare)
    whole = change is _commit_in_lib
    if whole:
        bare.add()
        bare.git("switch", "-q", "-c", BRANCH)
        said = bare.refused()
        assert "the tree is not clean: lib" in said[0]
    else:
        [said] = _to_settle(bare).values()
    commands = [line.strip() for line in said if line.startswith("      ")]
    known_kinds = ("stash", "commit", "checkout", "submodule update", "mkdir", "rm")
    kinds = [next(kind for kind in known_kinds if f" {kind} " in f" {each}") for each in commands]
    assert kinds == printed
    if printed == KEEP + BACK or change is _lib_behind_and_a_stash_shown:
        assert any("leaves behind a commit made inside lib" in line for line in said)

    recorded = bare.git("rev-parse", "HEAD:lib") if known else ""
    inside = bare.git("-C", "lib", "rev-parse", "HEAD") if (bare.root / "lib").is_dir() else ""
    # What is said to be done by hand, before the command or after it.
    if emptied := [line for line in said if line.startswith("  First empty lib/sub, and keep its directory: ")]:
        assert "or delete it" in emptied[0]
        shutil.rmtree(bare.root / "lib/sub")
        (bare.root / "lib/sub").mkdir()
    bare.shell("\n".join(command for kind, command in zip(kinds, commands, strict=True) if kind in followed))
    if change is _nested_just_added:
        assert any("move lib/sub out of the project, or delete it" in line for line in said)
        shutil.rmtree(bare.root / "lib/sub")
    if whole:
        bare.run()
        assert bare.status() == [f" M {RIGHTS}"]
    assert _to_settle(bare) == {}
    wanted = recorded if followed[-1:] in (BACK, CHECKOUT) else inside
    assert bare.git("rev-parse", "HEAD:lib") == bare.git("-C", "lib", "rev-parse", "HEAD") == wanted


def _on_disk(bare: Adoption, name: str, wanted: str) -> None:
    """Rename on the disk alone: git keeps the name that it has."""
    (bare.root / name).rename(bare.root / f"{name}.new")
    (bare.root / f"{name}.new").rename(bare.root / wanted)


def _skip_when_capitals_count(root: Path) -> None:
    (root / "CAPITALS").touch()
    found = (root / "capitals").exists()
    (root / "CAPITALS").unlink()
    if not found:
        pytest.skip("this disk tells capitals apart: the two names are two files")


def _docs(bare: Adoption) -> None:
    bare.put("Docs/guide.md", "A guide.\n")
    bare.commit()


def _docs_in_git(bare: Adoption) -> None:
    bare.put("Docs/project/guide.md", "A guide.\n")
    bare.commit()
    _on_disk(bare, "Docs", "docs")


def _docs_and_project_in_git(bare: Adoption) -> None:
    bare.put("Docs/Project/guide.md", "A guide.\n")
    bare.commit()
    _on_disk(bare, "Docs/Project", "Docs/project")
    _on_disk(bare, "Docs", "docs")


def _docs_twice_in_git(bare: Adoption) -> None:
    """The same directory on the disk, some files of it under each name."""
    _docs(bare)
    bare.put("docs/other.md", "Another.\n")
    blob = bare.git("hash-object", "-w", "docs/other.md")
    bare.git("update-index", "--add", "--cacheinfo", f"100644,{blob},docs/other.md")
    bare.git("commit", "-q", "-m", "another")


def _docs_ignored(bare: Adoption) -> None:
    bare.put(".gitignore", "guide.md\n")
    bare.commit()
    bare.put("Docs/guide.md", "A guide.\n")


def _docs_not_added(bare: Adoption) -> None:
    bare.put("Docs/guide.md", "A guide.\n")


def _docs_on_the_disk(bare: Adoption) -> None:
    bare.put("docs/guide.md", "A guide.\n")
    bare.commit()
    _on_disk(bare, "docs", "Docs")


@pytest.mark.parametrize("where", ["project", "adoption", "committed"])
def test_another_submodule_that_is_removed_for_good(with_lib: Adoption, where: str) -> None:
    """``git rm`` takes it out of ``.gitmodules`` too, which goes in the commit unless it holds the harness's part of an
    adoption that is not committed."""
    bare = with_lib
    if where != "project":
        bare.add()
        bare.git("switch", "-q", "-c", BRANCH)
    if where == "committed":
        bare.run()
    bare.git("rm", "-q", "lib")
    if where == "project":
        bare.add()
    said = bare.refused()
    assert not [line for line in said if "git stash" in line]
    [command] = [line.strip() for line in said if line.startswith("      ")]
    if where == "project":
        bare.shell("\n".join(_commands(said)))
    bare.shell(command)
    assert bare.committed() == ({"lib"} if where == "adoption" else {"lib", ".gitmodules"})
    if where == "project":
        bare.add()
    bare.run()
    assert bare.git("ls-files", "lib") == ""
    assert bare.status() == [f" M {RIGHTS}"]


def _files_in_place(bare: Adoption) -> None:
    bare.git("rm", "-q", "lib")
    bare.put("lib/ours.txt", "ours\n")
    bare.git("add", "lib/ours.txt")


def _undeclared_and_removed(bare: Adoption) -> None:
    _undeclared(bare)
    _lib_removed(bare)


def _undeclared_and_staged_as_removed(bare: Adoption) -> None:
    _undeclared(bare)
    _lib_staged_as_removed(bare)


def _undeclared_and_replaced(bare: Adoption) -> None:
    _undeclared(bare)
    _lib_replaced(bare)


def _never_filled(bare: Adoption) -> None:
    """The project was cloned without its submodules: ``lib`` is an empty directory."""
    bare.git("submodule", "--quiet", "deinit", "--force", "lib")
    _lib_staged_as_removed(bare)


@pytest.mark.parametrize(
    ("change", "left"),
    [
        (_files_in_place, ""),
        (_never_filled, ""),
        (_undeclared_and_removed, ""),
        (_undeclared_and_staged_as_removed, ""),
        (_undeclared_and_replaced, "lib"),
    ],
    ids=["files-in-its-place", "never-filled", "undeclared", "undeclared-clone-still-there", "undeclared-replaced"],
)
def test_another_submodule_that_cannot_be_put_back(
    with_lib: Adoption, change: Callable[[Adoption], None], left: str
) -> None:
    """``.gitmodules`` does not declare it any more, or nothing of it is there: what the person did is committed. What is
    still in its place goes first, by the stash that is printed for files, by hand for a directory."""
    bare = with_lib
    change(bare)
    bare.add()
    bare.git("switch", "-q", "-c", BRANCH)
    said = bare.refused()
    assert not [line for line in said if "submodule update" in line]
    [command] = [line.strip() for line in said if line.startswith("      ")]
    bare.shell("\n".join(line.strip() for line in said if line.startswith("  git stash")))
    if (bare.root / "lib").is_dir():
        assert any("Move lib out of the project" in line for line in said)
        shutil.rmtree(bare.root / "lib")
    bare.shell(command)
    assert bare.committed() == {"lib"}
    bare.run()
    assert bare.git("ls-files", "lib") == left
    assert bare.status() == [f" M {RIGHTS}"]


@pytest.mark.parametrize("gone", [False, True])
def test_a_repository_that_git_add_took(bare: Adoption, gone: bool) -> None:
    """With no ``.gitmodules`` but the harness's, which the undo removes: the commit does not name it."""
    bare.shell(f"git clone -q file://{bare.harness.origin} lib && git add lib")
    if gone:
        _lib_removed(bare)
    bare.add()
    said = bare.refused()
    [command] = [line.strip() for line in said if line.startswith("      ")]
    bare.shell("\n".join([*_commands(said), command]))
    bare.add()
    bare.run()
    assert bare.git("ls-files", "lib") == ("" if gone else "lib")
    assert bare.status() == [f" M {RIGHTS}"]


@pytest.mark.parametrize("adopting", [False, True])
def test_a_submodule_added_then_taken_out_by_hand(bare: Adoption, adopting: bool) -> None:
    """Git takes nothing out of its index while the change of ``.gitmodules`` is not staged: neither ``lib`` nor, in the
    undo, the harness."""
    bare.add_lib()
    bare.add()
    if adopting:
        bare.git("switch", "-q", "-c", BRANCH)
    _lib_removed(bare)
    bare.git("config", "-f", ".gitmodules", "--remove-section", "submodule.lib")
    said = bare.refused()
    [command] = [line.strip() for line in said if line.startswith("      ")]
    if not adopting:
        bare.shell("\n".join(_commands(said)))
        assert not (bare.root / "SPHarness").exists()
    bare.shell(command)
    if not adopting:
        assert bare.status() == []
        bare.add()
    bare.run()
    assert bare.git("ls-files", "lib") == ""
    assert bare.status() == [f" M {RIGHTS}"]


@pytest.mark.parametrize("adopting", [False, True])
def test_a_repository_that_git_holds_no_more(with_lib: Adoption, adopting: bool) -> None:
    """``.gitmodules`` still declares it: no stash would take it, and it is no submodule to put back."""
    bare = with_lib
    bare.git("rm", "-q", "--cached", "lib")
    bare.git("commit", "-q", "-m", "no lib")
    bare.add()
    if adopting:
        bare.git("switch", "-q", "-c", BRANCH)
    said = bare.refused()
    assert "the tree is not clean: lib/" in said[0]
    assert not [line for line in said if "git stash" in line]
    assert [line for line in said if line.startswith("  lib/ is a repository") and "delete it" in line]
    if not adopting:
        bare.shell("\n".join(_commands(said)))
    shutil.rmtree(bare.root / "lib")
    if not adopting:
        bare.add()
    bare.run()
    assert bare.status() == [f" M {RIGHTS}"]


def test_another_submodule_in_a_merge(with_lib: Adoption) -> None:
    """The merge is the person's to finish: no command is printed that would drop one of its sides."""
    bare = with_lib
    for branch in ("one", "two"):
        bare.git("switch", "-q", "-c", branch, SAMPLE_BASE)
        bare.shell("git submodule --quiet update --checkout -- lib")
        bare.shell(f"git -C lib commit -q --allow-empty -m {branch} && git commit -q -m {branch} -- lib")
    bare.add()
    bare.git("commit", "-q", "-m", "the harness")
    bare.git("branch", "-m", BRANCH)
    with pytest.raises(subprocess.CalledProcessError):
        bare.git("merge", "one")
    said = bare.refused()
    assert [line for line in said if line.startswith("  lib is a submodule in a merge")]
    assert not [line for line in said if line.startswith("      ")]


@pytest.mark.on_machine
@pytest.mark.parametrize(
    ("layout", "named", "tracked"),
    [
        (_docs, ["Docs"], True),
        (_docs_in_git, ["Docs"], True),
        (_docs_and_project_in_git, ["Docs", "docs/Project"], True),
        (_docs_twice_in_git, ["Docs"], True),
        (_docs_ignored, ["Docs"], False),
        (_docs_not_added, ["Docs"], False),
        (_docs_on_the_disk, ["Docs"], False),
    ],
    ids=["both", "git", "git-two-levels", "git-twice", "ignored", "not-added", "disk"],
)
def test_a_directory_whose_name_has_other_capitals(
    bare: Adoption, layout: Callable[[Adoption], None], named: list[str], tracked: bool
) -> None:
    """On a disk that ignores them, git would not see the skeletons written there, or would not commit them. What is
    printed, followed, works. ``tracked``: git has the other name, and the new one is to be committed. One case goes through
    the whole script."""
    _skip_when_capitals_count(bare.root)
    layout(bare)
    whole = layout is _docs_and_project_in_git
    if whole:
        bare.add()
        said = bare.refused()
        causes = [line for line in said if "its name must be" in line]
        assert [line.split(": ")[1:3] for line in causes] == [
            [name, f"its name must be {name.lower()}, where the harness writes"] for name in named
        ]
        renames = [line for line in said if line.startswith("Then rename ")]
        bare.shell("\n".join(_commands(said)))
    else:
        found = bare.script._other_capitals(bare.root)
        assert list(found) == [name.lower() for name in named]
        renames = [f"Then rename {bare.script._rename(wanted, other)}" for wanted, other in found.items()]
    assert [line.split()[2].rstrip(":") for line in renames] == named
    assert [("commit" in line) for line in renames] == [tracked] * len(named)
    bare.shell("\n".join(line.rpartition(": ")[2] for line in renames))
    if tracked:
        bare.git("commit", "-q", "-m", "the new name")
    if bare.status():
        bare.commit()
    if whole:
        bare.add()
        bare.run()
        assert "docs/project/rules.md" in bare.committed()
        assert bare.status() == [f" M {RIGHTS}"]
    assert bare.script._other_capitals(bare.root) == {}
    assert not [path for path in bare.git("ls-files").splitlines() if path.startswith(("Docs/", "docs/Project/"))]


@pytest.mark.on_machine
def test_other_capitals_once_the_harness_is_committed(adopted: Adoption) -> None:
    """A merge of the project's branch may bring them: they are renamed there, with nothing to undo."""
    _skip_when_capitals_count(adopted.root)
    adopted.put("docs/guide.md", "A guide.\n")
    blob = adopted.git("hash-object", "-w", "docs/guide.md")
    adopted.git("update-index", "--add", "--cacheinfo", f"100644,{blob},Docs/guide.md")
    adopted.git("commit", "-q", "-m", "a guide")
    said = adopted.refused()
    [rename] = [line for line in said if line.startswith("Rename Docs")]
    adopted.shell(rename.rpartition(": ")[2])
    adopted.git("commit", "-q", "-m", "the new name")
    adopted.run()
    assert "docs/guide.md" in adopted.git("ls-files").splitlines()


# --------------------------------------------------------------------------- #
# The undo
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    ("failed", "other"), [(False, False), (True, True)], ids=["refused", "failed-build-beside-another-submodule"]
)
def test_the_undo_works(make: Make, monkeypatch: pytest.MonkeyPatch, failed: bool, other: bool) -> None:
    import harness_env  # type: ignore[import-not-found]

    bare = make("lib" if other else "bare")
    before = bare.state(), bare.status(), bare.git("config", "--local", "--list")

    def fail(tree: Path) -> str:
        write_harness_python(tree)
        return "pip failed (exit 1)"

    bare.add()
    bare.put(".sph/python/cpython/bin/python3", "the harness's own, which a run got before its question\n")
    with monkeypatch.context() as patch:
        patch.setattr(harness_env, "build", fail)
        _, said = bare.run("y" if failed else "n", code=1 if failed else 2)
    assert (bare.root / ".sph" / "venv").exists() == failed
    bare.shell("\n".join(_commands(said)))
    assert (bare.state(), bare.status(), bare.git("config", "--local", "--list")) == before
    assert not (bare.root / "SPHarness").exists()
    bare.add()


# --------------------------------------------------------------------------- #
# An older Python
# --------------------------------------------------------------------------- #


def _same_quotes(text: str) -> list[int]:
    """The lines of ``text`` where a string inside an f-string has its quotes: a syntax newer than Python 3.9."""
    found, around = [], []
    for token in tokenize.generate_tokens(io.StringIO(text).readline):
        kind = tokenize.tok_name[token.type]
        quote = token.string.lstrip("rRbBuUfFtT")[:1]
        if kind in ("STRING", "FSTRING_START") and quote in around:
            found.append(token.start[0])
        if kind == "FSTRING_START":
            around.append(quote)
        elif kind == "FSTRING_END":
            around.pop()
    return found


@pytest.mark.parametrize(
    "name", ["adopt.py", "harness_env.py", "processes.py", "project_settings.py", "setup_checkout.py"]
)
def test_an_older_python_parses_what_refuses_it(name: str) -> None:
    text = (HARNESS_SCRIPTS / name).read_text(encoding="utf-8")
    ast.parse(text, feature_version=(3, 9))
    assert _same_quotes(text) == []
    assert _same_quotes("""x = f"{a['b']}"\ny = f"{a["b"]}"\n""") == [2]


def _started_by(adoption: Adoption, version: str) -> list[str]:
    """The command of the script, in the harness of the project, on a Python that says ``version``. It imports nothing of
    the harness but the modules that an old one reads."""
    script = adoption.root / "SPHarness" / "scripts" / "adopt.py"
    code = f"""
import sys
sys.path.insert(0, {str(script.parent)!r})
sys.argv = [{str(script)!r}]
import harness_env
harness_env._running = lambda: {version}
import adopt
assert ("utils" in sys.modules) == ({version} > (3, 10))
sys.exit(adopt.main([]))
"""
    return [sys.executable, "-c", code]


def test_an_old_python_is_refused(make: Make) -> None:
    adoption = make("whole")
    adoption.add()
    before = adoption.state()
    result = subprocess.run(_started_by(adoption, "(3, 8, 2)"), capture_output=True, text=True, check=False)
    said = result.stderr.splitlines()
    assert result.returncode == 2 and "needs Python 3.9 or newer" in said[0], said
    assert len(_of("error", said)) == 1
    assert "<a newer python> SPHarness/scripts/adopt.py" in said[1]
    assert adoption.state() == before
    adoption.shell("\n".join(_commands(said)))
    assert adoption.status() == []


@pytest.mark.many_files("it runs the scripts of the whole harness")
@pytest.mark.parametrize("version", ["(3, 9, 6)", "(99, 1, 0)"], ids=["old", "recent"])
def test_it_goes_on_with_the_harness_own_python(make: Make, tmp_path: Path, version: str) -> None:
    """Whatever Python starts it: once, isolated, up to its checks, and nothing is asked about it."""
    adoption = make("whole")
    adoption.add()
    adoption.push()
    log = tmp_path / "started"
    write_own_python(adoption.root, first=f'echo "$*" >>"{log}"')
    program = Program(tmp_path, FakeGitHub())
    env = {**os.environ, "PATH": program.path, "PYTHONDONTWRITEBYTECODE": "1"}
    result = program.run(_started_by(adoption, version), cwd=adoption.root, stdin=subprocess.DEVNULL, env=env)
    script = adoption.root / "SPHarness" / "scripts" / "adopt.py"
    assert [line for line in log.read_text().splitlines() if "adopt.py" in line] == [f"-E -s {script}"]
    [error] = _of("error", result.stderr.splitlines())
    assert result.returncode == 2 and error.startswith("the agents' rights need a yes typed in a terminal")


def test_a_failed_download_is_refused_and_undone(bare: Adoption, monkeypatch: pytest.MonkeyPatch) -> None:
    import harness_env  # type: ignore[import-not-found]

    def fail(folder: Path, version: str) -> None:
        write_files(folder, {".temp/half": "", ".lock": ""})
        raise harness_env._Refused("the download of Python failed (exit 1)")

    before = bare.state(), bare.status()
    bare.add()
    monkeypatch.setattr(harness_env, "go_on_own", bare.real_go_on_own)
    monkeypatch.setattr(harness_env, "TREE", bare.root)
    monkeypatch.setattr(harness_env, "_running", lambda: (3, 9, 6))
    monkeypatch.setattr(harness_env, "_download", fail)
    _, said = bare.run(code=2)
    [error] = _of("error", said)
    assert "the download of Python failed" in error and bare.asked == 0
    assert any(COMMAND in line for line in said)
    bare.shell("\n".join(_commands(said)))
    assert (bare.state(), bare.status()) == before
    assert not (bare.root / ".sph" / "python").exists()


# --------------------------------------------------------------------------- #
# The question
# --------------------------------------------------------------------------- #


def test_the_question_shows_the_rights(adoption: Adoption) -> None:
    """Every rule of the original but those of the harness's scripts, which are counted."""
    import sync_project  # type: ignore[import-not-found]

    asked = adoption.script.question(adoption.root, "acme/sample")
    rules = sync_project.settings_original(HARNESS_INSTALL)["permissions"]["allow"]
    others = [rule for rule in rules if "SPHarness/scripts/" not in rule]
    listed = {command for line in asked.splitlines() if line.startswith("  - ") for command in line[4:].split(", ")}
    assert {re.sub(r"^Bash\(|(:\*)?\)$", "", rule) for rule in others} <= listed
    assert f"{len(rules) - len(others)} rules" in asked
    hooks = "3 hooks run SPHarness/scripts/session_guard.py: "
    session = ('"repo adoption"', "one command remains to paste")
    for needed in ("acme/sample", BRANCH, "SPHarness/install/claude-settings.json", "auto-memory", hooks, *session):
        assert needed in asked, needed


# --------------------------------------------------------------------------- #
# The session
# --------------------------------------------------------------------------- #

SESSION = "repo adoption"


def _started(fake_claude: FakeClaude) -> list[list[str]]:
    return [call for call in fake_claude.calls() if call[:1] == ["--bg"]]


@pytest.mark.usefixtures("machine")
def test_the_session_of_the_adoption(adoption: Adoption, fake_claude: FakeClaude) -> None:
    by_hand = f"  cd {shlex.quote(str(adoption.root))} && claude -n '{SESSION}' --remote-control '{SESSION}' /sph-adopt"
    listed = {"id": "ab12", "sessionId": "ab12-full", "name": SESSION, "cwd": str(adoption.root), "pid": 4242}

    # Claude Code refuses to start it: nothing else is lost.
    said, _ = adoption.run(session=True)
    [call] = _started(fake_claude)
    assert call == ["--bg", "-n", SESSION, "--remote-control", SESSION, "/sph-adopt"]
    assert os.path.realpath(fake_claude.cwds()[-1]) == str(adoption.root)
    assert by_hand in said and said[-1] == GOES_ON

    # A run that neither asked nor committed starts none, whatever another project has open.
    fake_claude.background("e1c2")
    fake_claude.agents([{**listed, "cwd": str(adoption.root.parent / "another")}])
    said, _ = adoption.run(answer=None, session=True)
    assert len(_started(fake_claude)) == 1
    assert by_hand in said and said[-1] == GOES_ON

    # One that asked again starts it, unless it is open here.
    adoption.git("checkout", "--", RIGHTS)
    said, _ = adoption.run(session=True)
    assert len(_started(fake_claude)) == 2
    assert any(SESSION in line and "e1c2" in line for line in said)
    assert by_hand not in said and said[-1] == GOES_ON
    fake_claude.agents([listed])
    for answer in ("y", None):
        adoption.git("checkout", "--", RIGHTS) if answer else None
        said, _ = adoption.run(answer=answer, session=True)
        assert len(_started(fake_claude)) == 2
        assert any(SESSION in line and "ab12" in line for line in said)
        assert by_hand not in said and said[-1] == GOES_ON


@pytest.mark.usefixtures("machine")
@pytest.mark.parametrize("listed", [[], ["ok: one", "missing: two — do it"]], ids=["at_once", "midway"])
def test_a_project_check_that_crashes_stops_the_adoption(
    adoption: Adoption, fake_claude: FakeClaude, listed: list[str]
) -> None:
    """Python exits 1 then, as the check does when something is missing."""
    lines = [*(f"print({line!r})" for line in listed), 'raise RuntimeError("broken")']
    adoption.put("SPHarness/scripts/check_project.py", "\n".join(lines) + "\n")
    said, errors = adoption.run(code=1, session=True, as_process=True)
    [error] = _of("error", errors)
    assert "project check crashed" in error and "/sph-adopt" in error
    assert any(COMMAND in line for line in errors[errors.index(f"error: {error}") + 1 :])
    assert "RuntimeError: broken" in errors
    assert set(listed) <= set(said)
    assert _started(fake_claude) == [] and GOES_ON not in said


# --------------------------------------------------------------------------- #
# The entry files, and what git ignores
# --------------------------------------------------------------------------- #

METHOD = "@SPHarness/docs/method.md"


OURS = "# Ours\n\nRun it.\n"


@pytest.mark.parametrize(
    ("files", "links", "left", "expected"),
    [
        ({"AGENTS.md": "Ours.\n"}, {"CLAUDE.md": "AGENTS.md"}, ["CLAUDE.md"], {"AGENTS.md": f"Ours.\n\n{METHOD}\n"}),
        ({"CLAUDE.md": OURS}, {"AGENTS.md": "CLAUDE.md"}, ["AGENTS.md", "CLAUDE.md"], {"CLAUDE.md": OURS}),
        ({"tool.md": OURS}, {"CLAUDE.md": "tool.md"}, ["CLAUDE.md"], {"tool.md": OURS}),
        ({}, {}, [], {"CLAUDE.md": "@AGENTS.md\n"}),
        ({"CLAUDE.md": OURS}, {}, [], {"CLAUDE.md": f"{OURS}\n@AGENTS.md\n"}),
        ({"CLAUDE.md": "Ours.\n\n"}, {}, [], {"CLAUDE.md": "Ours.\n\n@AGENTS.md\n"}),
        ({"CLAUDE.md": "Ours.\r\n\r\nThe end."}, {}, [], {"CLAUDE.md": "Ours.\r\n\r\nThe end.\r\n\r\n@AGENTS.md\r\n"}),
        ({"CLAUDE.md": "@AGENTS.md\n\nOurs.\n"}, {}, [], {"CLAUDE.md": "@AGENTS.md\n\nOurs.\n"}),
        ({"AGENTS.md": f"{METHOD}\n"}, {}, [], {"AGENTS.md": f"{METHOD}\n"}),
        ({"CLAUDE.md": "```\nnever closed\n"}, {}, ["CLAUDE.md"], {"CLAUDE.md": "```\nnever closed\n"}),
    ],
    ids=[
        *(
            "claude-to-agents",
            "agents-to-claude",
            "claude-to-another",
            "none",
            "with-text",
            "blank-end",
            "windows-ends",
        ),
        *("claude-has-it", "agents-has-it", "open-block"),
    ],
)
def test_entry_files(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    files: dict[str, str],
    links: dict[str, str],
    left: list[str],
    expected: dict[str, str],
) -> None:
    """A link is left and named, at each run; a file receives its line once."""
    import adopt  # type: ignore[import-not-found]

    for name, text in files.items():
        (tmp_path / name).write_bytes(text.encode())
    for name, to in links.items():
        (tmp_path / name).symlink_to(to)
    for _ in range(2):
        adopt._skeletons(tmp_path)
        adopt._entry_files(tmp_path)
        assert _things("left", capsys.readouterr().out.splitlines()) == left
        assert {name: (tmp_path / name).read_bytes().decode() for name in expected} == expected
        assert {name: os.readlink(tmp_path / name) for name in links} == links
    if "AGENTS.md" not in {*files, *links}:
        assert MARK in (tmp_path / "AGENTS.md").read_text(encoding="utf-8")


def test_two_identical_entry_files(bare: Adoption) -> None:
    """Tied by a hook of the project: a line added to each would stop the commit of the adoption."""
    import check_project  # type: ignore[import-not-found]

    texts = {name: f"# {name}\n\n{OURS}" for name in ("AGENTS.md", "CLAUDE.md")}
    for name, text in texts.items():
        bare.put(name, text)
    bare.commit()
    hook = bare.root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text(
        "#!/bin/sh\ntail -n +2 AGENTS.md >.git/one\ntail -n +2 CLAUDE.md >.git/two\nexec cmp .git/one .git/two\n"
    )
    hook.chmod(0o755)
    bare.add()
    said, _ = bare.run()
    assert _things("left", said) == ["AGENTS.md", "CLAUDE.md"]
    assert {name: (bare.root / name).read_text(encoding="utf-8") for name in texts} == texts
    assert "SPHarness" in bare.committed()

    hook.unlink()
    bare.put("AGENTS.md", f"{texts['AGENTS.md']}\n{METHOD}\n")
    bare.put("CLAUDE.md", "@AGENTS.md\n")
    said = [str(line) for line in check_project.installation(bare.root)]
    assert {"ok: AGENTS.md", "ok: CLAUDE.md"} <= set(said)


@pytest.mark.on_machine
def test_an_entry_file_whose_name_has_other_capitals(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """On a disk that ignores them, git tracks it under its own name: the line would be written, and never committed."""
    import adopt  # type: ignore[import-not-found]

    (tmp_path / "claude.md").write_text("Ours.\n", encoding="utf-8")
    if not (tmp_path / "CLAUDE.md").exists():
        pytest.skip("this disk tells capitals apart: the two are two files")
    adopt._entry_files(tmp_path)
    [line] = _of("left", capsys.readouterr().out.splitlines())
    assert line.startswith("CLAUDE.md — ") and "claude.md" in line
    assert (tmp_path / "claude.md").read_text(encoding="utf-8") == "Ours.\n"


@pytest.mark.on_machine
def test_two_identical_entry_files_and_other_capitals(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    import adopt  # type: ignore[import-not-found]

    texts = {"AGENTS.md": f"# One\n\n{OURS}", "claude.md": f"# Two\n\n{OURS}"}
    write_files(tmp_path, texts)
    if not (tmp_path / "CLAUDE.md").exists():
        pytest.skip("this disk tells capitals apart: the two are two files")
    adopt._entry_files(tmp_path)
    agents, claude = _of("left", capsys.readouterr().out.splitlines())
    assert agents.startswith("AGENTS.md — ") and "mv " not in agents
    assert claude.startswith("CLAUDE.md — ") and claude.endswith("mv claude.md CLAUDE.md")
    assert {name: (tmp_path / name).read_text(encoding="utf-8") for name in texts} == texts


@pytest.mark.on_machine
def test_an_entry_file_that_git_has_under_other_capitals(bare: Adoption) -> None:
    """The line would be written in it, and never committed: it is left, with the commands after which the next run gives
    the line."""
    _skip_when_capitals_count(bare.root)
    bare.git("mv", "CLAUDE.md", "claude.md")
    bare.commit()
    _on_disk(bare, "claude.md", "CLAUDE.md")
    bare.add()
    said, _ = bare.run()
    [line] = _of("left", said)
    assert line.startswith("CLAUDE.md — ") and "under the name claude.md" in line
    assert (bare.root / "CLAUDE.md").read_text(encoding="utf-8") == SAMPLE_LIVED["CLAUDE.md"]

    command = re.search(r"git mv .* -m '[^']*'", line)
    assert command is not None
    bare.shell(command[0])
    assert bare.committed() == {"CLAUDE.md"}
    said, _ = bare.run()
    assert _of("left", said) == []
    assert (bare.root / "CLAUDE.md").read_text(encoding="utf-8") == SAMPLE_LIVED["CLAUDE.md"] + "\n@AGENTS.md\n"
    assert bare.status() == [f" M {RIGHTS}", " M CLAUDE.md"]


def test_an_ignored_file(bare: Adoption) -> None:
    """Of the sync, or a skeleton: written, left out of the commit, and named with its pattern by each run and by the
    project check."""
    # The project's own files under a pattern are tracked: git does not ignore them.
    bare.put(".gitignore", "/.claude/\n/docs/product/\n")
    bare.git("add", ".gitignore")
    bare.git("commit", "-q", "-m", "ours")
    bare.add()
    hidden = ".claude/commands/sph-release.md", "docs/product/principles.md"
    for _ in range(2):
        said, _ = bare.run(check=True)
        for path, pattern in zip(hidden, ("/.claude/", "/docs/product/"), strict=True):
            assert (bare.root / path).is_file()
            [line] = [line for line in _of("not committed", said) if line.startswith(f"{path} — ")]
            assert pattern in line
        assert f"{hidden[0]}, in git" in _things("missing", said)
        assert f"{hidden[1]}, in git" in _things("note", said)
        assert bare.committed().isdisjoint(hidden) and "docs/project/rules.md" in bare.committed()


# --------------------------------------------------------------------------- #
# The line, as it is typed
# --------------------------------------------------------------------------- #


@pytest.mark.many_files("it runs the scripts of the whole harness")
def test_the_line_in_a_terminal(make: Make, tmp_path: Path) -> None:
    """The scripts of the submodule, run by the line in a terminal, which gives the answer and which no step of the setup
    receives: one that leads a session, as they do, can take it from everyone on macOS."""
    bare = make("whole")
    program = Program(tmp_path, FakeGitHub())
    no_terminal = (
        """case " $* " in *" -m pip install "*) if [ -t 0 ]; then echo "pip: a terminal" >&2; exit 1; fi ;; esac"""
    )
    write_harness_python(bare.root, first=f"{no_terminal}\n{NO_PIP}")
    write_own_python(bare.root)
    line = f"{bare.line} && {shlex.quote(sys.executable)} SPHarness/scripts/adopt.py"
    ours, theirs = pty.openpty()
    try:
        os.write(ours, b"y\n")
        # The echo, read as a terminal window does: on macOS, the end of a session's leader may wait for it.
        assert b"".join(os.read(ours, 1) for _ in range(3)) == b"y\r\n"
        env = {**os.environ, "PATH": program.path, "PYTHONDONTWRITEBYTECODE": "1"}
        result = program.run(["sh", "-c", line], cwd=bare.root, stdin=theirs, env=env)
    finally:
        os.close(ours)
        os.close(theirs)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert bare.git("branch", "--show-current") == BRANCH and bare.committed() >= SKELETONS
    said = result.stdout.splitlines()
    assert f"{len(SKELETONS) + 1} missing" in said and said[-1] == GOES_ON


def test_the_line_is_the_same_on_the_two_pages_and_in_the_script() -> None:
    import adopt  # type: ignore[import-not-found]

    line = f"git submodule add -b release {adopt.URL} SPHarness && {COMMAND}\n"
    install = (HARNESS_DOCS / "install.md").read_text(encoding="utf-8")
    assert line in install and line in (HARNESS_DIR / "README.md").read_text(encoding="utf-8")
    # The section that the script names.
    assert "\n## Give an adoption up\n" in install
