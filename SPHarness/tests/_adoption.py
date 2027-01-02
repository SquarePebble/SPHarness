"""The sample project under adoption: ``SAMPLE_LIVED``, in which the line that a person types has added the harness, and
the script of the adoption run on it, in this process, with GitHub, the environment and the terminal replaced. For the
tests of ``adopt.py`` and of ``adoption.py``. Import it only as ``from SPHarness.tests._adoption import <names>``.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._paths import HARNESS_DIR, HARNESS_DOCS, HARNESS_INSTALL, HARNESS_SCRIPTS
from SPHarness.tests._sample import (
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
RIGHTS = ".claude/settings.json"
LABELS = ["kind:bug", "kind:feature", "target:product", "target:factory"]


class Adoption:
    """The sample, GitHub, and the script run on it."""

    def __init__(self, sample: Sample, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]) -> None:
        import adopt  # type: ignore[import-not-found]
        import check_project  # type: ignore[import-not-found]
        import harness_env  # type: ignore[import-not-found]
        import sync_project  # type: ignore[import-not-found]

        self.script = adopt
        self.sample = sample
        self.root = sample.main
        self.harness = HarnessOrigin.at(sample.root)
        self.github = FakeGitHub(labels=["bug"])
        self.asked = 0
        self.gone_on = 0  # how many times the script asked for the harness's own Python
        self.unpushed = False
        self._check, self._session = check_project.main, adopt._session
        self.real_go_on_own = harness_env.go_on_own
        self.real_project_check = adopt._project_check
        self._patch = monkeypatch
        self._capfd = capfd
        for module in (adopt, check_project, sync_project):
            monkeypatch.setattr(module, "REPO_ROOT", self.root)
        monkeypatch.setattr(harness_env, "build", self._build)
        monkeypatch.setattr(harness_env, "go_on_own", self._go_on_own)

    def _build(self, tree: Path) -> None:
        write_harness_python(tree)

    def _go_on_own(self) -> None:
        self.gone_on += 1

    @property
    def line(self) -> str:
        """The first half of what the person types."""
        return f"git submodule add -b release file://{self.harness.origin} SPHarness"

    def add(self) -> None:
        self.shell(self.line)

    def add_lib(self) -> None:
        """Add ``lib``, a submodule of the project's own, from the harness's repository, which stands for another one."""
        self.shell(f"git submodule add file://{self.harness.origin} lib")

    def shell(self, command: str) -> None:
        subprocess.run(["sh", "-ec", command], cwd=self.root, capture_output=True, text=True, check=True)

    def run(
        self,
        answer: str | None = "y",
        code: int = 0,
        *,
        check: bool = False,
        session: bool = False,
        as_process: bool = False,
    ) -> tuple[list[str], list[str]]:
        """One run, which must exit ``code``: what it says on stdout and on stderr. ``answer`` is the person's, ``None``
        for an input that is no terminal; ``check``, ``session``: with the project check at its end, and the session,
        which the others leave out; ``as_process``: with the project check started as a real run does, from the harness of
        the sample. The commits of the project are pushed first (:meth:`push`)."""

        def ask(prompt: str) -> str:
            self.asked += 1
            print(prompt)
            assert answer is not None
            return answer

        def in_process(_root: Path) -> None:
            if check:
                self._check([])

        self._patch.setattr(self.script.utils, "run_gh", self.github.gh)
        self._patch.setattr(self.script, "_project_check", self.real_project_check if as_process else in_process)
        self._patch.setattr(self.script, "_session", self._session if session else lambda root, start: None)
        self._patch.setattr("builtins.input", ask)
        self._patch.setattr(sys, "stdin", type("Input", (), {"isatty": lambda _: answer is not None})())
        self.push()
        self._capfd.readouterr()
        found = self.script.main([])
        out, err = self._capfd.readouterr()
        assert found == code, f"{out}\n{err}"
        return out.splitlines(), err.splitlines()

    def push(self) -> None:
        """GitHub has the commits of the project's branch, without which no adoption starts, unless :attr:`unpushed`."""
        if not self.unpushed and self.git("branch", "--show-current") != BRANCH:
            self.sample.git("push", "-q", "--no-recurse-submodules", "--force", "origin", "HEAD", check=False)

    def refused(self, answer: str | None = "y") -> list[str]:
        """A run that is refused, and that changes nothing: what it says on stderr."""
        self.push()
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
        head = (self.root / ".git" / "HEAD").read_text(encoding="utf-8")
        return self.files(), self.git("ls-files", "-s"), self.git("for-each-ref"), head, list(self.github.labels)

    def put(self, path: str, text: str) -> None:
        write_files(self.root, {path: text})

    def commit(self, message: str = "ours") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)


# The harness of the project under adoption: what stands for its renderer, which writes one agent.
_RENDERER = """\
import pathlib, sys
agents = pathlib.Path(sys.argv[sys.argv.index("--work-dir") + 1]) / ".claude" / "agents"
agents.mkdir(parents=True, exist_ok=True)
(agents / "sph-setup-task.md").write_text("An agent.\\n")
"""


def lived(work: Path, monkeypatch: pytest.MonkeyPatch, *, whole: bool = False) -> Sample:
    """The sample that lived, and the harness's own repository beside it: a stand-in of a few files or, ``whole``, all
    that a project receives, for a test that runs its scripts."""
    sample = make_sample(work, monkeypatch, empty=True)
    write_files(sample.main, SAMPLE_LIVED)
    sample.git("add", "-A")
    sample.git("commit", "-q", "-m", "a project that lives")
    sample.git("push", "-q")
    content = work / "content"
    write_files(content, {"VERSION": "1\n", ".gitignore": "__pycache__/\n", "scripts/render_agents.py": _RENDERER})
    if whole:
        shutil.rmtree(content / "scripts")
        for directory in (HARNESS_SCRIPTS, HARNESS_DOCS, HARNESS_INSTALL):
            shutil.copytree(directory, content / directory.name, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy(HARNESS_DIR / "sph", content)
    # Its versions are made on its bare repository alone (``HarnessOrigin.publish``).
    shutil.rmtree(publish_harness(work, content).clone)
    return sample


def adoption_state(
    name: str, root: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> Adoption:
    """A copy under ``root`` of the state ``name``, built once per run: "bare", the project before the line, "whole", the
    same with the whole harness, "lib", the same as "bare" with another submodule, ``lib``, committed, "added", after the
    line, "adopted", after a whole run."""

    def build(work: Path) -> None:
        # What a run replaces, its GitHub first, is not the test's.
        with pytest.MonkeyPatch.context() as patch:
            adoption = Adoption(lived(work, patch, whole=name == "whole"), patch, capfd)
            if name == "lib":
                adoption.add_lib()
                adoption.commit("lib")
                adoption.push()
            if name in ("added", "adopted"):
                adoption.add()
            if name == "adopted":
                adoption.run()

    state = built_state(f"adoption-{name}", build)
    root = root.resolve()
    adoption = Adoption(Sample.at(root, copy_state(state, root, monkeypatch)), monkeypatch, capfd)
    if name == "adopted":
        adoption.github.labels += ["scale:epic", *LABELS]
    return adoption
