"""``adopt.py``: what it leaves in a project that already lives, all that it refuses, and the way back.

The project is a sample with a process of its own (``SAMPLE_LIVED``), in which the line that a person types has added
the harness, from a local origin. GitHub is the fake one, as a program; the environment is a stand-in: no network. The
script runs in this process, on the sample, its answer given in place of the terminal's; one test runs the line as it is
typed, in a terminal of its own.
"""

from __future__ import annotations

import ast
import contextlib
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

from SPHarness.tests._fake_github import FakeGitHub, Program
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    SAMPLE_LIVED,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    make_sample,
    publish_harness,
    write_files,
)
from SPHarness.tests.conftest import write_harness_python

BRANCH = "sph-adoption"
COMMAND = "python3 SPHarness/scripts/adopt.py"
MARK = "SPHarness skeleton:"
RIGHTS = ".claude/settings.json"
IDEA = ".github/ISSUE_TEMPLATE/idea.yml"
SKELETONS = {
    "docs/project/context.md",
    "docs/project/rules.md",
    "docs/product/principles.md",
    ".sph/settings.json",
    "AGENTS.md",
    "scripts/project/verify.sh",
}
LABELS = ["kind:bug", "kind:feature", "target:product", "target:factory"]
UNDO = "To give up, and remove all that the line added:"
GIVE_UP = 'To give the adoption up: SPHarness/docs/install.md, "Give an adoption up".'
# The environment of a run in a process of its own: its interpreter is this one, and installs nothing.
_PYTHON = f"""#!/bin/sh
[ "$1 $2" = "-m pip" ] && exit 0
exec "{sys.executable}" "$@"
"""


class Cut(Exception):
    """The run is killed there."""


class Adoption:
    """The sample, GitHub, and the script run on it."""

    def __init__(
        self, sample: Sample, directory: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
    ) -> None:
        import adopt  # type: ignore[import-not-found]
        import harness_env  # type: ignore[import-not-found]
        import sync_project  # type: ignore[import-not-found]

        self.script = adopt
        self.sample = sample
        self.root = sample.main
        self.harness = HarnessOrigin.at(sample.root)
        self.program = Program(directory, FakeGitHub(labels=["bug"]))
        self.gh = adopt.utils.run_gh
        self.asked = 0
        self._patch = monkeypatch
        self._capfd = capfd
        monkeypatch.setenv("PATH", self.program.path)
        monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
        monkeypatch.setattr(adopt, "REPO_ROOT", self.root)
        monkeypatch.setattr(sync_project, "REPO_ROOT", self.root)
        monkeypatch.setattr(harness_env, "build", self._build)

    def _build(self, tree: Path) -> None:
        write_harness_python(tree)

    @property
    def line(self) -> str:
        """The first half of what the person types."""
        return f"git submodule add -b release file://{self.harness.origin} SPHarness"

    def add(self) -> None:
        self.shell(self.line)

    def shell(self, command: str) -> None:
        subprocess.run(["sh", "-ec", command], cwd=self.root, capture_output=True, text=True, check=True)

    def run(self, answer: str | None = "y", code: int = 0) -> tuple[list[str], list[str]]:
        """One run, which must exit ``code``: what it says on stdout, the project check included, and on stderr.
        ``answer`` is the person's, ``None`` for an input that is no terminal."""

        def ask(prompt: str) -> str:
            self.asked += 1
            print(prompt)
            assert answer is not None
            return answer

        self._patch.setattr(self.script.utils, "run_gh", self.gh)
        self._patch.setattr("builtins.input", ask)
        self._patch.setattr(sys, "stdin", type("Input", (), {"isatty": lambda _: answer is not None})())
        self._capfd.readouterr()
        found = self.script.main([])
        out, err = self._capfd.readouterr()
        assert found == code, f"{out}\n{err}"
        return out.splitlines(), err.splitlines()

    def refused(self, answer: str | None = "y") -> list[str]:
        """A run that is refused, and that changes nothing: what it says on stderr."""
        before = self.state()
        _, said = self.run(answer, code=2)
        assert self.state() == before
        assert said[0].startswith("error: ")
        return said

    def git(self, *args: str) -> str:
        return self.sample.git(*args).stdout.strip()

    def status(self) -> list[str]:
        return self.sample.git("status", "--porcelain", "--untracked-files=all").stdout.splitlines()

    def committed(self) -> set[str]:
        """What the last commit changed."""
        return set(self.git("show", "--name-only", "--format=", "HEAD").splitlines())

    def files(self) -> dict[str, bytes]:
        """Every file of the project, those of git and of the harness aside; a link by where it leads."""
        found = {}
        for path in sorted(self.root.rglob("*")):
            inside = path.relative_to(self.root)
            if inside.parts[0] == ".git" or "SPHarness" in inside.parts or (path.is_dir() and not path.is_symlink()):
                continue
            found[str(inside)] = os.readlink(path).encode() if path.is_symlink() else path.read_bytes()
        return found

    def state(self) -> tuple[Any, ...]:
        """All that a refusal must leave: the files, the index, the branches, the last commit and GitHub."""
        index, refs = self.git("ls-files", "-s"), self.git("for-each-ref")
        return self.files(), index, refs, self.git("rev-parse", "HEAD"), self.git("branch"), self.program.github.labels

    def put(self, path: str, text: str) -> None:
        write_files(self.root, {path: text})

    def commit(self, message: str = "ours") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)


def _lived(work: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The sample that lived, and the harness's own repository beside it."""
    sample = make_sample(work, monkeypatch, empty=True)
    write_files(sample.main, SAMPLE_LIVED)
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "a project that lives")
    sample.git("push", "-q")
    content = work / "content"
    for directory in (HARNESS_SCRIPTS, HARNESS_DOCS, HARNESS_INSTALL):
        shutil.copytree(directory, content / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(HARNESS_DIR / ".gitignore", content)
    publish_harness(work, content)


@pytest.fixture
def bare(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> Adoption:
    """The project before the line."""
    state = built_state("lived", lambda work: _lived(work, monkeypatch))
    root = (tmp_path / "sample").resolve()
    return Adoption(Sample.at(root, copy_state(state, root, monkeypatch)), tmp_path, monkeypatch, capfd)


@pytest.fixture
def adoption(bare: Adoption) -> Adoption:
    """The project once the line has added the harness."""
    bare.add()
    return bare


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

    assert sorted(adoption.program.github.labels) == sorted(["bug", "scale:epic", *LABELS])
    assert adoption.git("ls-remote", "--heads", "origin").splitlines() == [f"{before}\trefs/heads/{SAMPLE_BASE}"]
    assert {*SKELETONS} <= set(_of("written", said)) and {"CLAUDE.md", ".gitmodules"} <= set(_of("updated", said))
    assert _of("branch", said) == [f"{BRANCH}, cut from {SAMPLE_BASE} at {before[:7]} (a project that lives)"]
    assert _things("not committed", said) == [RIGHTS]


def test_only_the_skeletons_are_missing(adoption: Adoption) -> None:
    """And the project's own form that declares no lane. The project check has the last word."""
    said, _ = adoption.run()
    assert set(_things("missing", said)) == {*SKELETONS, IDEA}
    assert said[-1] == f"{len(SKELETONS) + 1} missing"


def test_a_second_run_changes_nothing(adoption: Adoption) -> None:
    adoption.run()
    before = adoption.state()
    said, _ = adoption.run(answer=None)
    assert (adoption.asked, adoption.state()) == (1, before)
    assert {line.split(": ")[0] for line in said} & {"written", "updated", "committed", "created"} == set()
    assert _things("not committed", said) == [RIGHTS]

    adoption.put("docs/project/context.md", "# Ours\n\nHalf written.\n")
    before = adoption.state()
    adoption.run(answer=None)
    assert adoption.state() == before
    assert " M docs/project/context.md" in adoption.status()


STEPS = (
    "_build",
    "_cut",
    "_keep_fetches",
    "_sync",
    "_labels",
    "_skeletons",
    "_entry_files",
    "_commit",
    "_project_check",
)


@pytest.mark.parametrize("step", STEPS)
def test_a_run_cut_in_the_middle_is_finished(adoption: Adoption, monkeypatch: pytest.MonkeyPatch, step: str) -> None:
    """It is killed right after ``step``; the next one leaves what a run in one go leaves."""
    real = getattr(adoption.script, step)

    def cut(*args: Any) -> None:
        real(*args)
        raise Cut

    with monkeypatch.context() as patch:
        patch.setattr(adoption.script, step, cut)
        with contextlib.suppress(Cut):
            adoption.run()
    adoption.run()
    assert adoption.git("log", "--format=%s", f"{SAMPLE_BASE}..{BRANCH}") == "Add the harness"
    assert SKELETONS | {"SPHarness", ".gitmodules", "CLAUDE.md", ".gitignore"} <= adoption.committed()
    assert adoption.status() == [f" M {RIGHTS}"]
    assert set(LABELS) <= set(adoption.program.github.labels)


def test_a_commit_that_a_hook_refuses_is_made_by_hand(adoption: Adoption) -> None:
    hook = adoption.root / ".git" / "hooks" / "commit-msg"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\ngrep -q "^chore: " "$1" || { echo "a type is missing" >&2; exit 1; }\n')
    hook.chmod(0o755)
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
    with adoption.program.changed() as github:
        github.refuse = {"label create"}
    said, warned = adoption.run()
    assert [line for line in warned if line.startswith("warning: the label kind:bug")]
    assert set(_things("missing", said)) == {*SKELETONS, IDEA, *(f"label {name}" for name in LABELS)}


# --------------------------------------------------------------------------- #
# The refusals
# --------------------------------------------------------------------------- #


def _gh_answers(code: int, said: str) -> Callable[[Adoption], None]:
    def change(adoption: Adoption) -> None:
        adoption.gh = FakeGitHub(answers={"repo view": [(code, "", said)]}).gh

    return change


def _untracked(adoption: Adoption) -> None:
    adoption.put("notes.txt", "mine\n")


def _taken_name(adoption: Adoption) -> None:
    adoption.git("reset", "-q", "--soft", "HEAD")
    adoption.put(".github/workflows/sph-harness.yml", "name: ours\n")
    adoption.git("add", ".github")
    adoption.git("commit", "-q", "-m", "ours", "--", ".github")


@pytest.mark.parametrize(
    ("change", "causes"),
    [
        (_gh_answers(4, "To get started with GitHub CLI, please run:  gh auth login"), ["gh is not logged in"]),
        (_gh_answers(1, "no git remotes found"), ["gh finds no repository of this project"]),
        (_untracked, ["the tree is not clean: notes.txt"]),
        (_taken_name, [".github/workflows/sph-harness.yml: the harness writes a file of this name"]),
    ],
    ids=["no-login", "no-repository", "not-clean", "sync"],
)
def test_a_refusal_changes_nothing(adoption: Adoption, change: Callable[[Adoption], None], causes: list[str]) -> None:
    change(adoption)
    said = adoption.refused()
    errors = _of("error", said)
    assert len(errors) == len(causes) and all(error.startswith(c) for error, c in zip(errors, causes, strict=True))
    assert adoption.asked == 0
    assert UNDO in said and GIVE_UP not in said
    assert any(COMMAND in line for line in said)


def _printed(said: list[str], after: str) -> str:
    """The commands printed under the line that starts with ``after``, the run of the script left out."""
    start = next(i for i, line in enumerate(said) if line.startswith(after)) + 1
    end = next((i for i, line in enumerate(said[start:], start) if not line.startswith("  ")), len(said))
    return "\n".join(line.strip().removesuffix(COMMAND).removesuffix(" && ") for line in said[start:end])


@pytest.mark.parametrize("again", [False, True], ids=["left", "line-typed-again"])
@pytest.mark.parametrize("other", [False, True], ids=["alone", "another-submodule"])
@pytest.mark.parametrize("way", ["go on", "start another one"])
def test_an_adoption_started_on_its_branch(bare: Adoption, again: bool, other: bool, way: str) -> None:
    """Back on the branch of the project, each of the two ways that the refusal prints works. Deleting the branch loses
    what was written there: it says so."""
    if other:
        bare.shell(f"git submodule add file://{bare.harness.origin} lib")
        bare.commit()
    bare.add()
    bare.run()
    bare.commit("the rights, read")
    bare.git("switch", "-q", SAMPLE_BASE)
    if again:
        bare.add()
    said = bare.refused()
    assert f"the branch {BRANCH} exists" in said[0]
    assert UNDO not in said
    [deletion] = [line for line in said if line.startswith("To start another one")]
    assert "loses" in deletion and "Give an adoption up" in deletion

    bare.shell(_printed(said, f"To {way}"))
    bare.run()
    assert bare.git("branch", "--show-current") == BRANCH
    assert bare.git("log", "--format=%s", f"{SAMPLE_BASE}..{BRANCH}").splitlines() == (
        ["the rights, read", "Add the harness"] if way == "go on" else ["Add the harness"]
    )


def _claude_elsewhere(adoption: Adoption) -> None:
    (adoption.root / ".claude").rename(adoption.root / "tools")
    (adoption.root / ".claude").symlink_to("tools")


def _rights_elsewhere(adoption: Adoption) -> None:
    (adoption.root / RIGHTS).rename(adoption.root / "rights.json")
    (adoption.root / RIGHTS).symlink_to("../rights.json")


def _docs_a_submodule(adoption: Adoption) -> None:
    adoption.shell(f"git submodule add file://{adoption.harness.origin} docs")


@pytest.mark.parametrize(
    ("change", "named"),
    [(_claude_elsewhere, ".claude"), (_rights_elsewhere, RIGHTS), (_docs_a_submodule, "docs")],
    ids=["linked-directory", "linked-settings", "submodule"],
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


@pytest.mark.parametrize("answer", ["n", "", "yep", None])
def test_without_a_yes_nothing_changes(adoption: Adoption, answer: str | None) -> None:
    said = adoption.refused(answer)
    assert adoption.asked == (answer is not None)
    assert len(_of("error", said)) == 1 and UNDO in said


def test_every_cause_is_said_at_once(adoption: Adoption) -> None:
    _untracked(adoption)
    _gh_answers(4, "log in")(adoption)
    said = adoption.refused(None)
    assert len(_of("error", said)) == 3
    # A stash or a commit made before the undo would take the harness too: the line is typed again.
    assert any(adoption.line in line for line in said)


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
    """It says where to type it, and the undo of what it did there works."""
    where = bare.root / "src" if place == "subdirectory" else bare.sample.root / "wt"
    if place == "worktree":
        bare.git("worktree", "add", "-q", "-b", "feature", str(where))
    top = bare.root if place == "subdirectory" else where
    bare.sample.git(*shlex.split(bare.line)[1:], cwd=where)
    monkeypatch.setattr(bare.script, "REPO_ROOT", where)
    said = bare.refused()
    assert str(bare.root) in said[0]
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


# --------------------------------------------------------------------------- #
# The undo
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize("other", [False, True], ids=["alone", "another-submodule"])
@pytest.mark.parametrize("failed", [False, True], ids=["refused", "failed-build"])
def test_the_undo_works(bare: Adoption, monkeypatch: pytest.MonkeyPatch, other: bool, failed: bool) -> None:
    import harness_env  # type: ignore[import-not-found]

    if other:
        bare.shell(f"git submodule add file://{bare.harness.origin} lib")
        bare.commit()
    before = bare.state(), bare.status(), bare.git("config", "--local", "--list")

    def fail(tree: Path) -> str:
        write_harness_python(tree)
        return "pip failed (exit 1)"

    bare.add()
    with monkeypatch.context() as patch:
        patch.setattr(harness_env, "build", fail)
        _, said = bare.run("y" if failed else "n", code=1 if failed else 2)
    assert (bare.root / ".sph" / "venv").exists() == failed
    bare.shell("\n".join(_commands(said)))
    assert (bare.state(), bare.status(), bare.git("config", "--local", "--list")) == before
    assert not (bare.root / "SPHarness").exists()

    bare.add()
    bare.run()
    assert "SPHarness" in bare.committed()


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


@pytest.mark.parametrize("name", ["adopt.py", "harness_env.py", "processes.py"])
def test_an_older_python_parses_what_refuses_it(name: str) -> None:
    text = (HARNESS_SCRIPTS / name).read_text(encoding="utf-8")
    ast.parse(text, feature_version=(3, 9))
    assert _same_quotes(text) == []
    assert _same_quotes("""x = f"{a['b']}"\ny = f"{a["b"]}"\n""") == [2]


def test_an_old_python_is_refused(adoption: Adoption) -> None:
    """It imports nothing of the harness but the two modules that it can parse."""
    code = f"""
import sys
sys.path.insert(0, {str(adoption.root / "SPHarness" / "scripts")!r})
import harness_env
harness_env._running = lambda: (3, 9)
import adopt
code = adopt.main([])
assert "utils" not in sys.modules and "project_settings" not in sys.modules
sys.exit(code)
"""
    before = adoption.state()
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    said = result.stderr.splitlines()
    assert result.returncode == 2 and re.match(r"error: the harness needs Python \d+\.\d+ or newer", said[0]), said
    assert "<a newer python> SPHarness/scripts/adopt.py" in said[1]
    assert adoption.state() == before
    adoption.shell("\n".join(_commands(said)))
    assert adoption.status() == []


# --------------------------------------------------------------------------- #
# The question
# --------------------------------------------------------------------------- #


def test_the_question_shows_the_rights(adoption: Adoption) -> None:
    """Every rule of the original but those of the harness's scripts, which are counted."""
    import sync_project  # type: ignore[import-not-found]

    said, _ = adoption.run()
    asked = "\n".join(said[: next(i for i, line in enumerate(said) if "[y/N]" in line)])
    rules = sync_project.settings_original(HARNESS_INSTALL)["permissions"]["allow"]
    others = [rule for rule in rules if "SPHarness/scripts/" not in rule]
    listed = {command for line in asked.splitlines() if line.startswith("  - ") for command in line[4:].split(", ")}
    assert {re.sub(r"^Bash\(|(:\*)?\)$", "", rule) for rule in others} <= listed
    assert f"{len(rules) - len(others)} rules" in asked
    hooks = "3 hooks run SPHarness/scripts/session_guard.py: "
    for needed in ("acme/sample", BRANCH, "SPHarness/install/claude-settings.json", "auto-memory", hooks):
        assert needed in asked, needed


# --------------------------------------------------------------------------- #
# The entry files, and what git ignores
# --------------------------------------------------------------------------- #

METHOD = "@SPHarness/docs/method.md"


def _link(adoption: Adoption, name: str, to: str) -> None:
    (adoption.root / name).unlink(missing_ok=True)
    (adoption.root / name).symlink_to(to)


def _claude_to_agents(adoption: Adoption) -> None:
    adoption.put("AGENTS.md", "Ours.\n")
    _link(adoption, "CLAUDE.md", "AGENTS.md")


def _agents_to_claude(adoption: Adoption) -> None:
    _link(adoption, "AGENTS.md", "CLAUDE.md")


def _claude_to_another(adoption: Adoption) -> None:
    adoption.put("docs/rules-of-a-tool.md", "Ours.\n")
    _link(adoption, "CLAUDE.md", "docs/rules-of-a-tool.md")


def _windows_ends(adoption: Adoption) -> None:
    (adoption.root / "CLAUDE.md").write_bytes(b"# Ours\r\n\r\nNo last line end.")


def _already_there(adoption: Adoption) -> None:
    adoption.put("CLAUDE.md", "@AGENTS.md\n\nOurs.\n")
    adoption.put("AGENTS.md", f"{METHOD}\n")


def _blank_end(adoption: Adoption) -> None:
    adoption.put("CLAUDE.md", "Ours.\n\n")


def _open_fence(adoption: Adoption) -> None:
    adoption.put("CLAUDE.md", "```\nnever closed\n")


@pytest.mark.parametrize(
    ("change", "left", "expected"),
    [
        (_claude_to_agents, ["CLAUDE.md"], {"AGENTS.md": f"Ours.\n\n{METHOD}\n", "CLAUDE.md": "AGENTS.md"}),
        (
            _agents_to_claude,
            ["AGENTS.md", "CLAUDE.md"],
            {"AGENTS.md": "CLAUDE.md", "CLAUDE.md": SAMPLE_LIVED["CLAUDE.md"]},
        ),
        (
            _claude_to_another,
            ["CLAUDE.md"],
            {"CLAUDE.md": "docs/rules-of-a-tool.md", "docs/rules-of-a-tool.md": "Ours.\n"},
        ),
        (_windows_ends, [], {"CLAUDE.md": "# Ours\r\n\r\nNo last line end.\r\n\r\n@AGENTS.md\r\n"}),
        (_already_there, [], {"CLAUDE.md": "@AGENTS.md\n\nOurs.\n", "AGENTS.md": f"{METHOD}\n"}),
        (_blank_end, [], {"CLAUDE.md": "Ours.\n\n@AGENTS.md\n"}),
        (_open_fence, ["CLAUDE.md"], {"CLAUDE.md": "```\nnever closed\n"}),
    ],
)
def test_entry_files(
    bare: Adoption, change: Callable[[Adoption], None], left: list[str], expected: dict[str, str]
) -> None:
    """A link is left and named, at each run; a file receives its line once."""
    change(bare)
    bare.commit()
    bare.add()
    for _ in range(2):
        said, _ = bare.run()
        assert _things("left", said) == left
        files = bare.files()
        assert {path: files[path].decode() for path in expected} == expected
    if "AGENTS.md" not in expected:
        assert MARK in (bare.root / "AGENTS.md").read_text(encoding="utf-8")


def test_an_entry_file_whose_name_has_other_capitals(bare: Adoption) -> None:
    """On a disk that ignores them, git tracks it under its own name: the line would be written, and never committed."""
    if not (bare.root / "claude.MD").exists():
        pytest.skip("this disk tells capitals apart: the two are two files")
    bare.git("mv", "CLAUDE.md", "claude.md")
    bare.commit()
    bare.add()
    for _ in range(2):
        said, _ = bare.run()
        [line] = _of("left", said)
        assert line.startswith("CLAUDE.md — ") and "claude.md" in line
        assert bare.status() == [f" M {RIGHTS}"]


def test_a_project_without_claude_md_gets_its_line_alone(bare: Adoption) -> None:
    (bare.root / "CLAUDE.md").unlink()
    bare.commit()
    bare.add()
    bare.run()
    assert (bare.root / "CLAUDE.md").read_text(encoding="utf-8") == "@AGENTS.md\n"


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
        said, _ = bare.run()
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


def test_the_line_in_a_terminal(bare: Adoption) -> None:
    """The scripts of the submodule, run by the line in a terminal, which gives the answer."""
    write_harness_python(bare.root, _PYTHON)
    line = f"{bare.line} && {shlex.quote(sys.executable)} SPHarness/scripts/adopt.py"
    ours, theirs = pty.openpty()
    try:
        os.write(ours, b"y\n")
        result = bare.program.run(["sh", "-c", line], cwd=bare.root, stdin=theirs)
    finally:
        os.close(ours)
        os.close(theirs)
    assert result.returncode == 0, f"{result.stdout}\n{result.stderr}"
    assert bare.git("branch", "--show-current") == BRANCH and bare.committed() >= SKELETONS
    assert result.stdout.splitlines()[-1] == f"{len(SKELETONS) + 1} missing"


def test_the_line_is_the_same_on_the_two_pages_and_in_the_script() -> None:
    import adopt  # type: ignore[import-not-found]

    line = f"git submodule add -b release {adopt.URL} SPHarness && {COMMAND}\n"
    install = (HARNESS_DOCS / "install.md").read_text(encoding="utf-8")
    assert line in install and line in (HARNESS_DIR / "README.md").read_text(encoding="utf-8")
    # The section that the script names.
    assert "\n## Give an adoption up\n" in install
