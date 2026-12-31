"""The sample project: what the in-process harness code sees by default.

Its prefix is ``SMP``, its base ``trunk``, its product ``src/sample/``, its
tests ``checks/`` (:data:`SAMPLE_PATHS`). The conftest's defaults answer its
names, base and paths (``SPHarness/tests/conftest.py``); a
test that needs a real repository builds one with :func:`make_sample` or
the ``sample`` fixture. Import it only as
``from SPHarness.tests._sample import <names>``.

- :data:`SAMPLE_NAMES` is ``task_names.TaskNames(SAMPLE_PREFIX)`` of the
  module imported at collection: for expected strings and module-level
  constants only. Names handed to in-process code are built at test time
  (:attr:`Sample.names`, or ``task_names.TaskNames(SAMPLE_PREFIX)``).
- :func:`make_sample` isolates git in the returned ``env`` and in the
  process environment, so in-process code that runs ``git`` reads no
  configuration of the developer.
- The sample is built once per run for each set of its arguments, and
  copied for each test (in a run without the harness's conftest, built in
  place): :func:`built_state` builds a shared state inside the
  first test that needs it, under a lock that the xdist workers share, and
  :func:`copy_state` gives a test its own copy, git's own files re-pointed to
  it. A test module builds its own states, on a copy of the sample, the same
  way; a build writes an absolute path nowhere but in git's files. A test that
  only reads its repository takes :func:`read_only_state`: one for the run,
  with no copy, where nothing can be written.
- A repository of a test is small: git's sample hooks and its logs are off, and
  the objects of a shared state are packed (:func:`_packed`).
- :data:`SAMPLE_BRICKS` are its bricks, for ``files``: in ``sh``, with
  no Python behind them; :data:`SAMPLE_ENTRY_FILES` its entry files.
- :data:`SAMPLE_LIVED` are the files of another project, which lived before the harness.
- :func:`make_submodule` turns the ``SPHarness/`` of a built project into a
  submodule, from a local origin, which :func:`publish_harness` makes: no
  network. :meth:`HarnessOrigin.publish` publishes a version there, as the
  harness's repository does: a ``release-v*`` tag on its release branch.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable, Container, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests import _reads
from SPHarness.tests._paths import HARNESS_SCRIPTS

# The modules that build constants from SAMPLE_NAMES import it at collection, before the autouse fixture of
# conftest.py puts SPHarness/scripts on sys.path: it is put there here (idempotent with the fixture).
if str(HARNESS_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(HARNESS_SCRIPTS))

import task_names  # type: ignore[import-not-found]  # noqa: E402

SAMPLE_PREFIX = "SMP"
SAMPLE_BASE = "trunk"
# The branch on which the harness's repository publishes it, that a project takes (SPHarness/docs/install.md).
HARNESS_RELEASE = "release"
SAMPLE_PRODUCT = "src/sample"
SAMPLE_TESTS = "checks"
# The sample's paths, unlike a real project's: a factory file inside the product's tests, a build file at
# the root, written with the trailing `/` that means nothing, and `tools/`, which no sample has.
SAMPLE_PATHS: dict[str, list[str]] = {
    "shipped": [f"{SAMPLE_PRODUCT}/"],
    "product": [f"{SAMPLE_TESTS}/"],
    "factory": ["scripts/", "tools/", f"{SAMPLE_TESTS}/test_build.py", "build.cfg/", ".gitignore"],
    "neutral": ["README.md"],
}
SAMPLE_SETTINGS: dict[str, Any] = {
    "project_prefix": SAMPLE_PREFIX,
    "base_branch": SAMPLE_BASE,
    "paths": SAMPLE_PATHS,
}
SAMPLE_NAMES = task_names.TaskNames(SAMPLE_PREFIX)

# The sample's bricks: each adds a line, its name and its arguments, to the file $SAMPLE_LOG names; an unknown verb does
# nothing. The check fails while the worktree holds a file `broken`; a worktree takes `local.txt` from the main checkout.
_LOG = 'echo "$(basename "$0") $*" >>"$SAMPLE_LOG"'
SAMPLE_BRICKS = {
    "scripts/project/verify.sh": f"""\
case "$1" in
    check | test | test-impacted | test-all) {_LOG} ;;
    *) exit 2 ;;
esac
[ "$1" != check ] || [ ! -e broken ] || {{ echo "broken: remove it, then bash scripts/project/verify.sh check"; exit 1; }}
""",
    "scripts/project/worktree.sh": f"""{_LOG}
cp "$1/local.txt" "$2/local.txt"
""",
    "scripts/project/after_merge.sh": f"""{_LOG}
echo "The sample is refreshed."
""",
    "scripts/project/release.sh": f"""{_LOG}
echo "$1" >VERSION
""",
}


def _rule(heading: str) -> str:
    """A section of the sample's rules, which points to the method's."""
    return (
        f'\n## {heading}\n\nThe method\'s rule: [SPHarness/docs/rules.md](../../SPHarness/docs/rules.md) "{heading}".\n'
    )


# The pages every project has (``targets.REQUIRED_PAGES``); the sample holds none of the optional ones.
SAMPLE_PAGES = {
    "docs/project/context.md": "# The sample\n\nWhat it is.\n",
    "docs/project/rules.md": "# The sample's rules\n"
    + "".join(map(_rule, ("Lanes", "The quality gate", "Doc maintenance"))),
    "docs/product/principles.md": (
        "# The sample's principles\n\nWhat every task respects.\n\n"
        "1. **The sample writes only in its own directory.** Everything it keeps is under the directory it is started in.\n"
    ),
}

# The entry files, which no sample holds unless it is given them.
SAMPLE_ENTRY_FILES = {
    "AGENTS.md": "# The sample\n\nWhat it is.\n\n@SPHarness/docs/method.md\n",
    "CLAUDE.md": "@AGENTS.md\n",
}

# A project that lived before the harness, with a process of its own: what an adoption finds, and must leave.
SAMPLE_LIVED = {
    "README.md": "The sample project.\n",
    "src/app.sh": "echo hello\n",
    "CLAUDE.md": "# The sample\n\nRun `make check` before each commit.\n",
    ".gitignore": "dist/\n*.log\n",
    ".claude/settings.json": json.dumps(
        {
            "permissions": {"allow": ["Bash(make check:*)"], "deny": ["Read(.env)"]},
            "hooks": {"Stop": [{"hooks": [{"type": "command", "command": "make lint"}]}]},
        },
        indent=4,
    )
    + "\n",
    ".claude/commands/ship.md": "Ship the project.\n",
    ".github/workflows/tests.yml": "name: tests\non: push\njobs: {}\n",
    # A form that declares no lane.
    ".github/ISSUE_TEMPLATE/idea.yml": 'name: An idea\ndescription: An idea\nlabels: ["enhancement"]\nbody: []\n',
}

SAMPLE_IDENTITY = ("Sample Author", "author@example.invalid")


@dataclass
class Sample:
    """A built sample: a bare ``origin`` and its clone ``main``, the main checkout, on the base."""

    root: Path
    origin: Path
    main: Path
    env: dict[str, str]
    settings: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def at(cls, root: Path, env: dict[str, str], settings: dict[str, Any] | None = None) -> Sample:
        """The sample laid out under ``root``: its origin ``origin.git`` and its main checkout ``repo``."""
        return cls(root=root, origin=root / "origin.git", main=root / "repo", env=env, settings=settings or {})

    @property
    def prefix(self) -> str:
        return str(self.settings.get("project_prefix", SAMPLE_PREFIX))

    @property
    def names(self) -> Any:
        """The names of the tracked prefix, built from the ``task_names`` imported now."""
        import task_names as current  # type: ignore[import-not-found]  # noqa: PLC0415 - the current import

        return current.TaskNames(self.prefix)

    @property
    def base(self) -> str:
        return str(self.settings.get("base_branch", SAMPLE_BASE))

    @property
    def product(self) -> Path:
        return self.main / SAMPLE_PRODUCT

    @property
    def worktrees(self) -> Path:
        """The settings' default worktrees directory: ``<main>-worktrees``."""
        return self.main.parent / f"{self.main.name}-worktrees"

    def git(self, *args: str, cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
        """``git <args>`` in ``cwd`` (``main`` when ``None``), with :attr:`env`."""
        return subprocess.run(
            ["git", *args], cwd=str(cwd or self.main), env=self.env, capture_output=True, text=True, check=check
        )

    def push_from_elsewhere(
        self, files: Mapping[str, str | Recorded | None], branch: str = SAMPLE_BASE, *, message: str = "someone else's"
    ) -> str:
        """Another computer pushes one commit on ``branch``, with ``files`` over the last one (:func:`commit_on`): the
        main checkout has neither the commit nor the ref. The commit."""
        return commit_on(self.origin, branch, files, start=self.base, message=message)


@dataclass(frozen=True)
class Recorded:
    """The commit that a repository records for a submodule."""

    commit: str


def refs_of(repository: Path, under: str = "refs/heads") -> dict[str, str]:
    """The references that the git directory ``repository`` holds ``under`` a place, the branches by default: the name of
    each one there, and its commit (a tag, its object)."""
    listed = subprocess.run(
        ["git", "--git-dir", str(repository), "for-each-ref", "--format=%(objectname) %(refname)", under],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    return {name.removeprefix(f"{under}/"): commit for commit, _, name in (line.partition(" ") for line in listed)}


def commit_on(
    repository: Path,
    branch: str,
    files: Mapping[str, str | Recorded | None],
    *,
    start: str | None = SAMPLE_BASE,
    message: str = "a change",
    tag: str | None = None,
    programs: Container[str] = (),
) -> str:
    """One more commit on ``branch`` of the git directory ``repository``, which no checkout is on, as a push from another
    computer leaves it, with no hook run: ``files`` over the last one, a path with no text deleted, a :class:`Recorded` a
    submodule, the paths of ``programs`` executable; under ``tag`` too. A ``branch`` that is not there is cut from
    ``start``, ``None`` for the first commit of the repository. The commit.

    One ``git fast-import``, where a clone, a commit and a push start some thirty processes.
    """
    last = branch if branch in refs_of(repository) else start

    def data(text: str) -> bytes:
        content = text.encode()
        return b"data %d\n%s\n" % (len(content), content)

    name, email = SAMPLE_IDENTITY
    stream = [f"commit refs/heads/{branch}\nmark :1\ncommitter {name} <{email}> now\n".encode(), data(message)]
    if last is not None:
        stream.append(f"from refs/heads/{last}^0\n".encode())
    for path, content in files.items():
        if content is None:
            stream.append(f"D {path}\n".encode())
        elif isinstance(content, Recorded):
            stream.append(f"M 160000 {content.commit} {path}\n".encode())
        else:
            mode = "100755" if path in programs else "100644"
            stream += [f"M {mode} inline {path}\n".encode(), data(content)]
    if tag is not None:
        stream.append(f"reset refs/tags/{tag}\nfrom :1\n\n".encode())
    # One pack, whatever its size: git would start another command to unpack a small one.
    done = subprocess.run(
        ["git", "-c", "fastimport.unpackLimit=1", "fast-import", "--quiet", "--date-format=now"],
        cwd=repository,
        input=b"".join([*stream, b"get-mark :1\n"]),
        capture_output=True,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()
    return done.stdout.decode().strip()


def write_files(root: Path, files: dict[str, str]) -> None:
    """``files`` (path relative to ``root`` → text) under ``root``."""
    for relative, text in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def write_sample_pages(root: Path) -> None:
    """:data:`SAMPLE_PAGES` under ``root``: a render in a bare directory needs them."""
    write_files(root, SAMPLE_PAGES)


# --------------------------------------------------------------------------- #
# The shared states: built once per run, copied for each test
# --------------------------------------------------------------------------- #

# Where the run's shared states are: the conftest sets it when the run starts (:func:`use_states`).
_STATES: list[Path] = []
# The file of a state that names the directory it was built in, which its copies re-point.
_BUILT_IN = ".built-in"


# The settings of git that keep a test's repository small: no sample hooks, no logs.
SMALL = "[init]\n\ttemplateDir =\n[core]\n\tlogAllRefUpdates = false\n"


def run_directory(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The directory of the run, shared by its xdist workers: the parent of each worker's base, else the base."""
    base = tmp_path_factory.getbasetemp()
    return base.parent if os.environ.get("PYTEST_XDIST_WORKER") else base


def use_states(directory: Path) -> None:
    """The shared states of this process's tests are built under ``directory``."""
    _STATES[:] = [directory]


def states_directory() -> Path:
    """The directory of the run, for what outlives a test: its own temporary directory is deleted when it passed."""
    assert _STATES, "the conftest names the run's directory of the shared states"
    return _STATES[0]


@contextlib.contextmanager
def _locked(path: Path) -> Iterator[None]:
    """An exclusive lock on ``path``, shared by the processes of the run; closing the file releases it."""
    with path.open("a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        yield


def _built(done: Path, build: Callable[[Path], None], *, pack: bool = True) -> Path:
    """``done``, built once per run: by ``build`` in a temporary sibling, renamed into place once complete, the objects
    of its repositories packed.

    A build that fails leaves nothing: the next test that needs it builds it again, and fails on the real error. Each
    test that takes it has read what its build read (``SPHarness/tests/_reads.py``).
    """
    reads = done.parent / f"{done.name}.reads"
    if not done.is_dir():
        done.parent.mkdir(parents=True, exist_ok=True)
        with _locked(done.parent / f"{done.name}.lock"):
            if not done.is_dir():
                work = done.parent / f"{done.name}.building"
                shutil.rmtree(work, ignore_errors=True)
                work.mkdir()
                try:
                    with _reads.kept(reads):
                        build(work)
                    if pack:
                        _packed(work)
                except BaseException:
                    shutil.rmtree(work, ignore_errors=True)
                    raise
                work.rename(done)
    _reads.give(reads)
    return done


def _packed(root: Path) -> None:
    """The objects of each repository under ``root`` in one pack, those that nothing refers to included, and its references
    in one file: three files, where each had its own."""
    found = []
    for directory, dirs, files in os.walk(root):
        if "objects" in dirs and "HEAD" in files:
            dirs.remove("objects")
            found.append(directory)
    for repository in found:
        for command in (
            ["-c", "pack.writeReverseIndex=false", "repack", "-a", "-d", "-k", "-q"],
            ["pack-refs", "--all"],
        ):
            subprocess.run(["git", "--git-dir", repository, *command], check=True, capture_output=True)


def state_key(*parts: Any) -> str:
    """A short name for the arguments ``parts`` of a state: two builds with the same arguments share it."""
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


def built_state(name: str, build: Callable[[Path], None]) -> Path:
    """The shared state ``name``, built by ``build`` in the current test when no test of the run has built it yet.

    ``build`` writes the state under the directory it is given, the sample's layout (:func:`make_sample`), its git
    isolated in its ``gitconfig``; the directory is recorded, for :func:`copy_state`. A test never writes into the
    state it gets: it takes a copy.
    """

    def recorded(work: Path) -> None:
        build(work)
        (work / _BUILT_IN).write_text(str(work), encoding="utf-8")

    return _built(states_directory() / "states" / name, recorded)


def _git_metadata(root: Path) -> Iterator[Path]:
    """The files of git's own under ``root`` that may name a path: a worktree's ``.git`` file, and every file of a
    repository's directory (``.git``, a bare ``*.git``) but its objects and its index."""
    for directory, dirs, files in os.walk(root):
        here = Path(directory)
        inside = any(part == ".git" or part.endswith(".git") for part in here.relative_to(root).parts)
        if inside and "objects" in dirs:
            dirs.remove("objects")
        for name in files:
            if inside and name != "index" or name == ".git":
                yield here / name


def copy_state(state: Path, dst: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Copy the shared ``state`` under ``dst``, re-pointed to the copy, and isolate git there; the process environment.

    The build's directory is rewritten to the copy's in git's own files (:func:`_git_metadata`) and in the copy's
    ``gitconfig``: the remotes, the worktree links, the submodules' remotes and URLs. No other file is: a build writes
    an absolute path nowhere else, and makes no symlink. The URL that a committed ``.gitmodules`` holds cannot change:
    the copy's ``gitconfig``, which every repository of the copy reads, maps the build's directory to the copy's, as a
    path and as a ``file://`` address: ``git clone`` takes a path as it is written, and maps an address alone.
    Nothing runs on the state itself.
    """
    dst = dst.resolve()
    _copy(state, dst, dst)
    return _isolate(dst, monkeypatch)


def read_only_state(state: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict[str, str]]:
    """The shared ``state`` for a test that only reads it: one copy for the run, which no test can write in, for its files
    and its directories are read-only; its directory, and the process environment, whose git is isolated there.

    ``git status``, which would refresh the index of the repository, goes on without.
    """
    done = states_directory() / "read-only" / state.name

    def build(work: Path) -> None:
        # Git's files name the directory where the copy will be.
        copy = work / "state"
        _copy(state, copy, done / "state")
        for directory, dirs, files in os.walk(copy, topdown=False):
            for name in (*files, *dirs):
                path = Path(directory) / name
                if not path.is_symlink():
                    path.chmod(path.stat().st_mode & ~0o222)
        copy.chmod(0o555)

    root = _built(done, build, pack=False) / "state"
    return root, _isolate(root, monkeypatch)


def let_them_go() -> None:
    """The read-only states can be deleted again: pytest, which deletes the directory of a run that it chose, does not
    get past a directory where nothing can be written."""
    for states in _STATES:
        for directory, dirs, _ in os.walk(states / "read-only"):  # from the top: each is opened before it is read
            for name in dirs:
                path = Path(directory) / name
                if not path.is_symlink():
                    path.chmod(0o755)


def _copy(state: Path, dst: Path, final: Path) -> None:
    """Copy ``state`` under ``dst``, re-pointed to ``final``, where the copy will be."""
    built = (state / _BUILT_IN).read_text(encoding="utf-8").encode()
    shutil.copytree(
        state, dst, symlinks=True, dirs_exist_ok=True, ignore=lambda d, _: [_BUILT_IN] if d == str(state) else []
    )
    here = str(final).encode()
    for path in [*_git_metadata(dst), dst / "gitconfig"]:
        if path.is_file() and not path.is_symlink():
            data = path.read_bytes()
            if built in data:
                path.write_bytes(data.replace(built, here))
    with (dst / "gitconfig").open("a", encoding="utf-8") as config:
        for scheme in ("", "file://"):
            config.write(f'[url "{scheme}{final}/"]\n\tinsteadOf = {scheme}{built.decode()}/\n')


def clear_git_variables(monkeypatch: pytest.MonkeyPatch) -> None:
    """Git is told nothing by the environment: a repository that is not the test's, settings that win over every file,
    a template of hooks."""
    for name in [name for name in os.environ if name.startswith("GIT_")]:
        monkeypatch.delenv(name)


def _isolate(root: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Git reads the configuration of ``root`` only, in the process environment; that environment."""
    home = root / "home"
    isolation = {
        "GIT_CONFIG_GLOBAL": str(root / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }
    clear_git_variables(monkeypatch)
    for key, value in isolation.items():
        monkeypatch.setenv(key, value)
    return dict(os.environ)


# --------------------------------------------------------------------------- #
# The sample
# --------------------------------------------------------------------------- #


def make_sample(
    root: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    settings: dict[str, Any] | None = None,
    files: dict[str, str] | None = None,
    empty: bool = False,
) -> Sample:
    """The sample under ``root``: ``origin.git`` (bare, on the base) and its clone ``repo``.

    One commit, pushed; ``empty``, it holds nothing. Else: ``.sph/settings.json`` (:data:`SAMPLE_SETTINGS`
    updated with ``settings``), ``src/sample/__init__.py``, ``README.md``,
    :data:`SAMPLE_PAGES` and ``files`` (repository-relative path → text). A copy of the sample built once per run for
    these arguments.
    """
    tracked = {**SAMPLE_SETTINGS, **(settings or {})}
    content = (
        {}
        if empty
        else {
            ".sph/settings.json": json.dumps(tracked, indent=2) + "\n",
            f"{SAMPLE_PRODUCT}/__init__.py": '"""The sample product."""\n',
            "README.md": "The sample project.\n",
            **SAMPLE_PAGES,
            **(files or {}),
        }
    )
    base = str(tracked.get("base_branch", SAMPLE_BASE))
    root.mkdir(parents=True, exist_ok=True)
    root = root.resolve()
    if _STATES:
        state = built_state(
            f"sample-{state_key(base, content)}", lambda work: _build_sample(work, monkeypatch, base, content)
        )
        env = copy_state(state, root, monkeypatch)
    else:
        # A run without the harness's conftest (the tests of the project around it) names no run directory: the
        # sample is built in place, for this test alone.
        env = _build_sample(root, monkeypatch, base, content)
    return Sample.at(root, env, tracked)


def _build_sample(root: Path, monkeypatch: pytest.MonkeyPatch, base: str, content: dict[str, str]) -> dict[str, str]:
    """The sample's repositories under ``root``, holding ``content``, and its git configuration; the isolated process
    environment."""
    (root / "home").mkdir(exist_ok=True)
    (root / "gitconfig").write_text(
        f"[user]\n\tname = {SAMPLE_IDENTITY[0]}\n\temail = {SAMPLE_IDENTITY[1]}\n"
        f"[init]\n\tdefaultBranch = {SAMPLE_BASE}\n[advice]\n\tdetachedHead = false\n"
        # No housekeeping: git would start it, two processes, after each commit, fetch, push and merge.
        "[gc]\n\tauto = 0\n[maintenance]\n\tauto = false\n"
        # A submodule from a local origin, which git refuses by default.
        '[protocol "file"]\n\tallow = always\n' + SMALL,
        encoding="utf-8",
    )
    env = _isolate(root, monkeypatch)
    sample = Sample.at(root, env)
    subprocess.run(["git", "init", "-q", "--bare", "-b", base, str(sample.origin)], env=env, check=True)
    subprocess.run(
        ["git", "clone", "-q", str(sample.origin), str(sample.main)], env=env, check=True, capture_output=True
    )
    # An empty clone's HEAD follows init.defaultBranch, not the origin's: name the base.
    sample.git("checkout", "-q", "-B", base)
    write_files(sample.main, content)
    sample.git("add", "-A")
    sample.git("commit", "-q", "--allow-empty", "-m", "sample")
    sample.git("push", "-q", "-u", "origin", base)
    return env


@dataclass
class HarnessOrigin:
    """The harness's own repository: its bare ``origin``, and ``clone``, where its versions are made, apart from every
    checkout of the project. It is on the base of the sample, which is a name like another there."""

    origin: Path
    clone: Path

    @classmethod
    def at(cls, root: Path) -> HarnessOrigin:
        """The harness's repository laid out under ``root``, beside the sample: ``harness.git`` and its clone
        ``harness``."""
        return cls(origin=root / "harness.git", clone=root / "harness")

    def git(self, *args: str, cwd: Path | None = None) -> str:
        """``git <args>`` in ``cwd`` (:attr:`clone` when ``None``), in the isolated environment of the process."""
        result = subprocess.run(["git", *args], cwd=str(cwd or self.clone), capture_output=True, text=True, check=True)
        return result.stdout.strip()

    def version(self, files: dict[str, str], *, branch: str = SAMPLE_BASE) -> str:
        """Publish a new version, ``files`` written over the last one, on ``branch``; its commit."""
        return commit_on(self.origin, branch, files, message="a version")

    def publish(self, number: str, files: dict[str, str] | None = None, *, removed: tuple[str, ...] = ()) -> str:
        """Publish the version ``number`` (``YYYY.MM.DD.N``) as the harness's repository does: one commit on its
        release branch, ``files`` written over the last one and ``removed`` deleted, with its ``VERSION``, under the
        tag ``release-v<number>``; its commit."""
        content = {**(files or {}), "VERSION": f"{number}\n", **dict.fromkeys(removed)}
        programs = [path for path in content if os.access(self.clone / path, os.X_OK)]
        tag, message = f"release-v{number}", f"Publish v{number}"
        return commit_on(self.origin, HARNESS_RELEASE, content, message=message, tag=tag, programs=programs)

    def published(self, number: str) -> str:
        """The commit of the version ``number``, published before."""
        return refs_of(self.origin, "refs/tags")[f"release-v{number}"]

    def commit_inside(self, tree: Path) -> str:
        """Make a commit in the submodule of ``tree``, which nobody publishes; the commit."""
        inside = tree / "SPHarness"
        write_files(inside, {"mine.py": "mine\n"})
        self.git("add", "mine.py", cwd=inside)
        self.git("commit", "-q", "-m", "mine", cwd=inside)
        return self.git("rev-parse", "HEAD", cwd=inside)

    def recorded_elsewhere(self, commit: str, *, branch: str = SAMPLE_BASE) -> None:
        """``branch`` of the project's origin, beside the harness's, records ``commit``: pushed from another computer."""
        project = self.origin.parent / "origin.git"
        commit_on(project, branch, {"SPHarness": Recorded(commit)}, message="move the harness")

    def drop(self, branch: str) -> None:
        """Delete ``branch`` on the origin: its commits stay there, on no branch."""
        self.git("push", "-q", "origin", "--delete", branch)

    def gone(self) -> None:
        """The origin cannot be reached any more; :meth:`back` undoes it."""
        self.origin.rename(self.origin.with_suffix(".away"))

    def back(self) -> None:
        self.origin.with_suffix(".away").rename(self.origin)


def publish_harness(root: Path, content: Path) -> HarnessOrigin:
    """The harness's own repository, under ``root``: one commit, pushed to its base and published on its release
    branch, that holds the directory ``content``, which is moved there."""
    harness = HarnessOrigin.at(root)
    harness.git("init", "-q", "--bare", str(harness.origin), cwd=root)
    content.rename(harness.clone)
    harness.git("init", "-q")
    harness.git("remote", "add", "origin", str(harness.origin))
    harness.git("add", "-A")
    harness.git("commit", "-q", "-m", "the harness")
    harness.git("push", "-q", "-u", "origin", SAMPLE_BASE)
    harness.git("push", "-q", "origin", f"HEAD:refs/heads/{HARNESS_RELEASE}")
    return harness


def make_submodule(root: Path, main: Path) -> HarnessOrigin:
    """Turn the directory ``SPHarness/`` of the checkout ``main`` into a submodule, whose origin is under ``root``: one
    commit, pushed. It is added as ``SPHarness/docs/install.md`` says, by an address, which a copy of a shared state can
    clone again (:func:`copy_state`)."""
    harness = publish_harness(root, main / "SPHarness")
    harness.git("rm", "-r", "-q", "--cached", "SPHarness", cwd=main)
    url = f"file://{harness.origin}"
    harness.git("submodule", "--quiet", "add", "-b", HARNESS_RELEASE, url, "SPHarness", cwd=main)
    harness.git("config", "-f", ".gitmodules", "submodule.SPHarness.fetchRecurseSubmodules", "false", cwd=main)
    harness.git("add", ".gitmodules", cwd=main)
    harness.git("commit", "-q", "-m", "the harness is a submodule", cwd=main)
    harness.git("push", "-q", cwd=main)
    return harness
