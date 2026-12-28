"""Tests for ``SPHarness/scripts/release.py``: the checks around the release.

The release runs on the sample: its base ``trunk`` (the setting
``base_branch``) and a sample release step, the brick ``release.sh``, that records its
directory and its version, and changes a file of the main checkout.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from SPHarness.tests._ci_runs import Clock, ci_run
from SPHarness.tests._fake_github import FakeGitHub
from SPHarness.tests._sample import (
    SAMPLE_BASE,
    HarnessOrigin,
    Sample,
    built_state,
    copy_state,
    make_sample,
    make_submodule,
)
from SPHarness.tests.conftest import harness_missing, write_brick, write_harness_python, write_settings

_SHA = "a" * 40
# The first line of a sample brick: it records its directory and its arguments in ``<log>``.
_LOG = """printf '%s|%s\\n' "$PWD" "$*" >> {log}"""
_STEP = (
    _LOG.format(log="step.log")
    + """
echo "the step says out"
echo "the step says err" >&2
exit {status}"""
)


class FakeRepo:
    """Answers the git calls of ``release.py``; records them."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.answers: dict[tuple[str, ...], tuple[int, str]] = {
            ("rev-parse", "HEAD"): (0, _SHA),
            ("rev-parse", f"origin/{SAMPLE_BASE}"): (0, _SHA),
            ("rev-parse", f"{_SHA}^@"): (0, _SHA),  # the version commit, on the approved one
            ("diff", "--cached", "--quiet"): (1, ""),
        }
        self.remote: dict[str, str] = {}
        self.unreachable = False  # origin cannot be read: ls-remote fails
        self.unreadable: set[str] = set()  # the refs of origin whose read alone fails
        self.answer_lost = False  # origin takes the push, and the connection drops before it says so

    def git(self, args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
        key = tuple(args)
        self.calls.append(key)
        if args[0] == "push":
            assert args[:3] == ["push", "--atomic", "origin"]
            self.remote |= {ref: sha for sha, ref in (refspec.split(":") for refspec in args[3:])}
            if self.answer_lost:
                return subprocess.CompletedProcess(args, 128, "", "fatal: the remote end hung up unexpectedly")
        if args[:2] == ["ls-remote", "origin"] and (self.unreachable or args[2] in self.unreadable):
            return subprocess.CompletedProcess(args, 128, "", "fatal: could not read from remote repository")
        if args[:2] == ["ls-remote", "origin"]:
            sha = self.remote.get(args[2])
            return subprocess.CompletedProcess(args, 0, f"{sha}\t{args[2]}\n" if sha else "", "")
        rc, out = self.answers.get(key, (0, ""))
        return subprocess.CompletedProcess(args, rc, out, "boom" if rc else "")


@pytest.fixture(autouse=True)
def _no_real_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that reaches the real repository depends on its tags, so on the day it runs."""
    import pr_ready  # type: ignore[import-not-found]
    import release

    def refuse(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError(f"release.py called the real repository: {args}")

    monkeypatch.setattr(release, "run_git", refuse)
    monkeypatch.setattr(pr_ready, "run_gh", refuse)


def _next_tag(monkeypatch: pytest.MonkeyPatch, repo: FakeRepo) -> str:
    """The tag the fake repository's release will get, computed against that repository."""
    import release

    monkeypatch.setattr(release, "run_git", repo.git)
    return release.determine_next_tag()


def _project(main: Path, settings: dict[str, Any] | None = None, status: int = 0) -> Path:
    """The sample's settings under ``main`` (base ``trunk``, updated with ``settings``) and its release step, which
    exits ``status``."""
    write_settings(main, {"base_branch": SAMPLE_BASE, **(settings or {})})
    return write_brick(main, "release.sh", _STEP.format(status=status))


def _step_runs(main: Path, log_name: str = "step.log") -> list[list[str]]:
    """The runs a sample brick recorded in ``log_name``: its directory and its arguments, each."""
    log = main / log_name
    return [line.split("|") for line in log.read_text().splitlines()] if log.exists() else []


def _push(tag: str, released: str) -> tuple[str, ...]:
    """The one push of a release: the commit ``released``, on the base and under the tag."""
    return ("push", "--atomic", "origin", f"{released}:refs/heads/{SAMPLE_BASE}", f"{released}:refs/tags/{tag}")


def _published(repo: FakeRepo) -> list[tuple[str, ...]]:
    """The calls that stage, commit, tag or push: what a refused release never makes."""
    return [
        call for call in repo.calls if call[0] in ("add", "commit", "push") or call[0] == "tag" and call[1] != "--list"
    ]


def _run(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    repo: FakeRepo,
    argv: list[str],
    *,
    render: tuple[int, str] = (0, ""),
    branch: str = SAMPLE_BASE,
) -> int:
    """``release.main`` on the fakes; ``render`` is the exit code and the stderr of the render's subprocess."""
    import release

    if not (tmp_path / ".sph" / "settings.json").exists():
        _project(tmp_path)
    monkeypatch.setattr(release, "run_git", repo.git)
    monkeypatch.setattr(release, "get_current_branch", lambda: branch)
    monkeypatch.setattr(release, "get_main_worktree", lambda: tmp_path)

    def run_render(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert cmd[1:] == [str(tmp_path / "SPHarness/scripts/render_agents.py"), "--work-dir", str(tmp_path)]
        repo.calls.append(("render",))
        return subprocess.CompletedProcess(cmd, render[0], "", render[1])

    write_harness_python(tmp_path)
    monkeypatch.setattr(release, "run", run_render)
    monkeypatch.setattr(sys, "argv", ["release.py", *argv])
    return release.main()


def _out(capsys: pytest.CaptureFixture[str]) -> Any:
    return json.loads(capsys.readouterr().out)


def test_dry_run_pulls_renders_and_names_tag_and_head(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    repo = FakeRepo()
    assert _run(monkeypatch, tmp_path, repo, ["--dry-run"]) == 0
    assert repo.calls.index(("pull",)) < repo.calls.index(("render",))
    out = _out(capsys)
    assert out["dry_run"] is True
    assert out["head"] == _SHA
    assert out["tag"].startswith("v")
    assert _published(repo) == []


def test_a_failed_render_warns_and_the_release_goes_on(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    render = (1, "a line\nerror: broken template\n")
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"], render=render) == 0
    captured = capsys.readouterr()
    assert captured.err == (
        "warning: agent render failed (error: broken template); run python SPHarness/scripts/render_agents.py\n"
    )
    assert json.loads(captured.out)["dry_run"] is True


@pytest.mark.parametrize(
    ("key", "answer", "error"),
    [
        (("pull",), (1, ""), "git pull failed"),
        (("status", "--porcelain"), (0, "something"), "the working tree is not clean"),
        (
            ("log", "--oneline", f"origin/{SAMPLE_BASE}..{SAMPLE_BASE}"),
            (0, "something"),
            f"{SAMPLE_BASE} has commits that origin does not",
        ),
    ],
    ids=["pull", "tree", "commits"],
)
def test_unsafe_tree_is_refused(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    key: tuple[str, ...],
    answer: tuple[int, str],
    error: str,
) -> None:
    """The real release, with the approved tag and commit: refused before its step."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    repo.answers[key] = answer
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 1
    assert _out(capsys)["error"].startswith(error)
    assert _step_runs(tmp_path) == []
    assert _published(repo) == []


@pytest.mark.parametrize(
    "argv",
    [
        ["--tag", "v1"],
        ["--dry-run", "--tag", "v1", "--head", _SHA],
        ["--state", "v1", "--dry-run"],
        ["--wait", "v1", "--state", "v1"],
        ["--wait", "v1", "--tag", "v1", "--head", _SHA],
    ],
)
def test_the_real_run_needs_the_approved_dry_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    repo = FakeRepo()
    assert _run(monkeypatch, tmp_path, repo, argv) == 2
    assert repo.calls == []


@pytest.mark.parametrize("changed", ["head", "tag"])
def test_a_changed_head_releases_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], changed: str
) -> None:
    """Nor does another tag on the same commit: the approval was given the day before, or a release came in between."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    approved = ["--tag", tag, "--head", "b" * 40] if changed == "head" else ["--tag", "v2020.01.01.0", "--head", _SHA]
    assert _run(monkeypatch, tmp_path, repo, approved) == 1
    assert "nothing was released" in _out(capsys)["error"]
    assert _step_runs(tmp_path) == []
    assert _published(repo) == []


def test_release_publishes_and_checks_the_remote(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """Stdout is one JSON object, whatever the step prints."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 0
    out = json.loads(capfd.readouterr().out)
    assert out["status"] == "released"
    assert out["checks"] == {"tag_on_origin": True, "base_on_origin": "same"}
    assert _step_runs(tmp_path) == [[str(tmp_path), tag.lstrip("v")]]
    commit = ("commit", "-m", f"bump version to {tag.lstrip('v')}")
    assert _published(repo) == [("add", "--all"), commit, _push(tag, _SHA), ("tag", "--no-sign", tag, _SHA)]


@pytest.mark.parametrize("tag_read", [False, True], ids=["nothing", "tag-only"])
def test_a_release_that_cannot_be_read_back_is_sent_and_not_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], tag_read: bool
) -> None:
    """Origin took the push, then could not be asked: told as a failure, the user would release again."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    repo.unreadable = {f"refs/heads/{SAMPLE_BASE}", *([] if tag_read else [f"refs/tags/{tag}"])}
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 0
    out = _out(capsys)
    unknown = "unknown: GitHub could not be reached"
    assert out["status"] == "released"
    assert out["checks"] == {"tag_on_origin": True if tag_read else unknown, "base_on_origin": unknown}


@pytest.mark.parametrize("asked", [True, False], ids=["asked", "unreachable"])
def test_a_push_that_origin_took_is_released_though_it_ends_on_an_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], asked: bool
) -> None:
    """The connection drops once origin took the push: origin is asked whether the tag is there. When it cannot be
    asked, the error stays, and the state never says that the tag was not sent."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    repo.answer_lost, repo.unreachable = True, not asked
    code = _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA])
    out = _out(capsys)
    if asked:
        assert (code, out["status"]) == (0, "released")
        assert out["checks"] == {"tag_on_origin": True, "base_on_origin": "same"}
        assert ("tag", "--no-sign", tag, _SHA) in repo.calls
    else:
        assert code == 1
        assert out["error"] == f"git {' '.join(_push(tag, _SHA))} failed"
        assert out["state"]["remote_tag"] == "unknown: GitHub could not be reached"


def test_a_second_release_of_the_day_gets_the_next_index(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    from datetime import datetime

    today = datetime.now().strftime("%Y.%m.%d")
    repo = FakeRepo()
    repo.answers[("tag", "--list", f"v{today}.*")] = (0, f"v{today}.0\nv{today}.1\n")
    tag = _next_tag(monkeypatch, repo)
    assert tag == f"v{today}.2"
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 0
    assert _out(capsys)["status"] == "released"


def test_the_render_runs_the_pulled_scripts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The pull may change any script; the render reads them all from the tree, none from the modules
    the release loaded before the pull."""
    import release
    import targets  # type: ignore[import-not-found]

    assert not hasattr(targets, "PULLED")
    scripts = tmp_path / "SPHarness" / "scripts"
    scripts.mkdir(parents=True)
    (scripts / "targets.py").write_text("PULLED = 'new'\n", encoding="utf-8")
    (scripts / "render_agents.py").write_text(
        "import pathlib, sys, targets\npathlib.Path(sys.argv[2], 'rendered').write_text(targets.PULLED)\n",
        encoding="utf-8",
    )
    write_harness_python(tmp_path)
    monkeypatch.setattr(release, "get_main_worktree", lambda: tmp_path)
    release.render_agents_after_pull()
    assert capsys.readouterr() == ("", "")
    assert (tmp_path / "rendered").read_text(encoding="utf-8") == "new"


def test_without_the_harness_environment_the_render_warns(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import release

    monkeypatch.setattr(release, "get_main_worktree", lambda: tmp_path)
    release.render_agents_after_pull()
    assert capsys.readouterr().err == (
        f"warning: agent render failed ({harness_missing(tmp_path)}); run python SPHarness/scripts/render_agents.py\n"
    )


# --------------------------------------------------------------------------- #
# The harness as a submodule
# --------------------------------------------------------------------------- #

UPDATE = "git submodule update --init SPHarness"


def _build_project(work: Path, submodule: bool) -> None:
    """The sample, whose release step is the script ``../step.sh`` that a test writes beside the checkout. ``../other``,
    another clone, holds a commit that it has not pushed yet. ``submodule``: its harness is one, whose render records its
    version."""
    with pytest.MonkeyPatch.context() as patch:
        files = {"scripts/project/release.sh": "set -e\n. ../step.sh\n", "VERSION": "before\n"}
        if submodule:
            files["SPHarness/scripts/render_agents.py"] = _render("1")
        sample = make_sample(work, patch, files=files)
        if submodule:
            make_submodule(sample.root, sample.main)
            (sample.main / ".git" / "info" / "exclude").write_text("rendered\n.sph/venv\n", encoding="utf-8")
            write_harness_python(sample.main)
        other = sample.root / "other"
        sample.git("clone", "-q", str(sample.origin), str(other))
        (other / "merged.txt").write_text("merged\n", encoding="utf-8")
        sample.git("add", "-A", cwd=other)
        sample.git("commit", "-q", "-m", "unapproved", cwd=other)


@pytest.fixture
def sample(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """A copy of the project of :func:`_build_project`, its harness a submodule when the test takes ``harness``."""
    submodule = "harness" in request.fixturenames
    state = built_state(f"release-{submodule}", lambda work: _build_project(work, submodule))
    root = (tmp_path / "sample").resolve()
    return Sample.at(root, copy_state(state, root, monkeypatch))


@pytest.fixture
def harness(sample: Sample, monkeypatch: pytest.MonkeyPatch) -> HarnessOrigin:
    """The sample's ``SPHarness/`` is a submodule; its main checkout is the current directory, and git is real."""
    import release

    import utils  # type: ignore[import-not-found]

    monkeypatch.setattr(release, "run_git", utils.run_git)
    monkeypatch.chdir(sample.main)
    return HarnessOrigin.at(sample.root)


def _render(version: str) -> str:
    return f"import pathlib, sys\npathlib.Path(sys.argv[2], 'rendered').write_text({version!r})\n"


def _pulled(harness: HarnessOrigin) -> str:
    """Origin's base records a new version of the harness, which the pull will bring."""
    commit = harness.version({"scripts/render_agents.py": _render("2")})
    harness.recorded_elsewhere(commit)
    return commit


def test_the_pulled_version_of_the_submodule_renders_the_agents(
    sample: Sample, harness: HarnessOrigin, capsys: pytest.CaptureFixture[str]
) -> None:
    import release

    commit = _pulled(harness)
    release.prepare(SAMPLE_BASE)
    assert harness.git("rev-parse", "HEAD", cwd=sample.main / "SPHarness") == commit
    assert (sample.main / "rendered").read_text(encoding="utf-8") == "2"
    assert capsys.readouterr() == ("", "")


def test_the_work_in_the_submodule_is_left_and_refuses_the_release(
    sample: Sample, harness: HarnessOrigin, capsys: pytest.CaptureFixture[str]
) -> None:
    """The warning says to save it first."""
    import release

    inside = sample.main / "SPHarness"
    (inside / "scripts" / "render_agents.py").write_text(_render("mine"), encoding="utf-8")
    _pulled(harness)
    with pytest.raises(release.ReleaseError, match="the working tree is not clean"):
        release.prepare(SAMPLE_BASE)
    [warning] = capsys.readouterr().err.splitlines()
    assert warning.startswith("warning: ") and " first, then run: " in warning and warning.endswith(UPDATE)
    assert (inside / "scripts" / "render_agents.py").read_text(encoding="utf-8") == _render("mine")


def test_a_submodule_that_is_not_filled_lets_the_release_go_on(
    sample: Sample, harness: HarnessOrigin, capsys: pytest.CaptureFixture[str]
) -> None:
    """Git calls the tree clean: the two warnings say that the harness is not there and that nothing was rendered."""
    import release

    sample.git("submodule", "--quiet", "deinit", "-f", "SPHarness")
    (sample.main / "SPHarness" / "mine.log").write_text("mine\n", encoding="utf-8")
    release.prepare(SAMPLE_BASE)
    left, render = capsys.readouterr().err.splitlines()
    assert left.startswith("warning: ") and "it holds mine.log" in left
    assert render.startswith("warning: agent render failed (")


# --------------------------------------------------------------------------- #
# The base that moves during the release step, on real git
# --------------------------------------------------------------------------- #

# What the step writes: the tracked version file and a new, untracked one.
_WRITES = 'echo "$1" >VERSION\necho notes >NOTES\n'
# A pull request merged from another computer, and what a finish then runs in the main checkout.
_MERGED_ELSEWHERE = "git -C ../other push -q origin HEAD\n"
_MERGED_HERE = f"{_MERGED_ELSEWHERE}git fetch -q origin\ngit merge -q --ff-only origin/{SAMPLE_BASE}\n"
_COMMITTED_HERE = "git commit -q --allow-empty -m unapproved\n"


def _release_for_real(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, step: str, slip: tuple[str, str] | None = None
) -> tuple[int, str, str]:
    """The approved release of the sample, whose release step is ``step``, on real git: its exit code, its tag and the
    approved commit. ``slip``, a git command of the release and a script: someone runs the script in the checkout just
    before the release runs that command."""
    import release

    import utils  # type: ignore[import-not-found]

    (sample.root / "step.sh").write_text(step, encoding="utf-8")

    def run_git(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if slip is not None and args[0] == slip[0]:
            subprocess.run(["bash", "-e", "-c", slip[1]], cwd=sample.main, env=sample.env, check=True)
        return utils.run_git(args, **kwargs)

    monkeypatch.setattr(release, "run_git", run_git)
    monkeypatch.chdir(sample.main)
    tag, head = release.determine_next_tag(), _commit(sample, "HEAD")
    monkeypatch.setattr(sys, "argv", ["release.py", "--tag", tag, "--head", head])
    return release.main(), tag, head


def _commit(sample: Sample, ref: str, cwd: Path | None = None) -> str:
    return sample.git("rev-parse", ref, cwd=cwd).stdout.strip()


def _assert_nothing_released(sample: Sample) -> None:
    """No tag and no version commit, here or on origin."""
    for repository in (sample.main, sample.origin):
        assert sample.git("tag", "--list", cwd=repository).stdout == ""
        assert "bump version" not in sample.git("log", "--format=%s", SAMPLE_BASE, cwd=repository).stdout


def _assert_set_aside(sample: Sample, tag: str, detail: str) -> None:
    """The tree is as it was before the step, whose files are in one stash entry that names ``tag``, as ``detail``
    says."""
    assert sample.git("status", "--porcelain").stdout == ""
    assert (sample.main / "VERSION").read_text(encoding="utf-8") == "before\n"
    [entry] = sample.git("stash", "list", "--format=%h %gs").stdout.splitlines()
    commit, message = entry.split(" ", 1)[0], entry.split(": ", 1)[1]
    assert tag in message
    assert message in detail
    # The list is shared by every worktree: the entry is told by its commit, never as the last one.
    assert commit in detail
    assert "git stash drop stash@{<n>}" in detail
    files = sample.git("stash", "show", "--include-untracked", "--name-only", "stash@{0}").stdout.split()
    assert sorted(files) == ["NOTES", "VERSION"]


@pytest.mark.parametrize("move", [_MERGED_HERE, _MERGED_ELSEWHERE, _COMMITTED_HERE], ids=["here", "elsewhere", "local"])
def test_a_base_that_moves_during_the_release_step_publishes_nothing(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], move: str
) -> None:
    """The user approved a commit: one that reaches the base during the step was in neither the dry run nor the trial."""
    code, tag, head = _release_for_real(sample, monkeypatch, _WRITES + move)
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"{SAMPLE_BASE} changed since the approved dry run; nothing was released"
    assert out["tag"] == tag
    assert set(out["state"]) == {"status", "unpushed", "local_tag", "remote_tag"}
    assert head in out["detail"]
    _assert_nothing_released(sample)
    left = head if move == _COMMITTED_HERE else _commit(sample, "HEAD", cwd=sample.root / "other")
    assert _commit(sample, SAMPLE_BASE, cwd=sample.origin) == left
    _assert_set_aside(sample, tag, out["detail"])


def test_a_step_that_changed_nothing_leaves_no_stash_when_the_base_moved(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _, _ = _release_for_real(sample, monkeypatch, _MERGED_HERE)
    out = _out(capsys)
    assert code == 1
    assert out["error"].startswith(f"{SAMPLE_BASE} changed since the approved dry run")
    assert "stash" not in out["detail"]
    assert sample.git("stash", "list").stdout == ""
    _assert_nothing_released(sample)


def test_a_checkout_that_left_the_base_during_the_step_publishes_nothing(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The commit is still the approved one: its version commit would go to the other branch, and the tag with it."""
    code, tag, head = _release_for_real(sample, monkeypatch, f"{_WRITES}git switch -q -c topic\n")
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"Must be on {SAMPLE_BASE} branch, currently on topic"
    assert _commit(sample, "topic") == _commit(sample, SAMPLE_BASE, cwd=sample.origin) == head
    _assert_nothing_released(sample)
    _assert_set_aside(sample, tag, out["detail"])


def test_a_change_that_the_stash_does_not_take_is_never_said_to_be_there(
    sample: Sample, harness: HarnessOrigin, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """A plain ``git pull`` brings a version of the harness, a submodule, whose files stay at the old one: git calls the
    tree changed, and its stash takes nothing."""
    commit = harness.version({"scripts/render_agents.py": _render("2")})
    move = (
        f"git -C ../other update-index --cacheinfo 160000,{commit},SPHarness\n"
        f"git -C ../other commit -q -m 'move the harness'\n{_MERGED_ELSEWHERE}git pull -q\n"
    )
    code, _, _ = _release_for_real(sample, monkeypatch, move)
    out = _out(capsys)
    assert code == 1
    assert out["error"].startswith(f"{SAMPLE_BASE} changed since the approved dry run")
    assert "still in the working tree" in out["detail"]
    assert "git stash drop" not in out["detail"]
    assert sample.git("stash", "list").stdout == ""


def test_files_that_cannot_be_set_aside_are_said_to_be_still_there(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The refusal keeps its reason, and never says that the files are in the stash when they are not."""
    code, _, _ = _release_for_real(sample, monkeypatch, f"{_WRITES}{_MERGED_HERE}touch .git/index.lock\n")
    out = _out(capsys)
    assert code == 1
    assert out["error"].startswith(f"{SAMPLE_BASE} changed since the approved dry run")
    assert "still in the working tree" in out["detail"]
    assert "index.lock" in out["detail"]
    assert "VERSION" in out["state"]["status"]
    _assert_nothing_released(sample)


def test_an_unreachable_origin_after_the_step_commits_nothing(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    away = sample.origin.with_suffix(".away")
    code, tag, head = _release_for_real(sample, monkeypatch, f"{_WRITES}mv '{sample.origin}' '{away}'\n")
    away.rename(sample.origin)
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"git fetch origin {SAMPLE_BASE} failed"
    assert _commit(sample, "HEAD") == head
    _assert_nothing_released(sample)
    _assert_set_aside(sample, tag, out["detail"])


def test_the_base_and_the_tag_are_pushed_together(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Origin refuses the tag: its base does not get a version that no tag names."""
    hook = sample.origin / "hooks" / "update"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text('#!/bin/sh\ncase "$1" in refs/tags/*) exit 1 ;; esac\n', encoding="utf-8")
    hook.chmod(0o755)
    code, tag, head = _release_for_real(sample, monkeypatch, _WRITES)
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"git {' '.join(_push(tag, _commit(sample, 'HEAD')))} failed"
    assert _commit(sample, SAMPLE_BASE, cwd=sample.origin) == head
    assert out["state"]["local_tag"] == out["state"]["remote_tag"] == ""
    assert f"bump version to {tag.lstrip('v')}" in out["state"]["unpushed"]


@pytest.mark.parametrize("step", [_WRITES, "true\n"], ids=["wrote", "wrote-nothing"])
def test_a_base_that_did_not_move_is_published(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], step: str
) -> None:
    """The approved commit, with the version commit on top when the step wrote something, is the base and the tag of
    origin."""
    code, tag, head = _release_for_real(sample, monkeypatch, step)
    out = _out(capsys)
    assert code == 0
    assert out["checks"] == {"tag_on_origin": True, "base_on_origin": "same"}
    released = _commit(sample, SAMPLE_BASE, cwd=sample.origin)
    assert _commit(sample, tag, cwd=sample.origin) == _commit(sample, tag) == released
    assert _commit(sample, f"{released}~1" if step == _WRITES else released) == head


def test_the_push_sends_the_commit_already_read(sample: Sample, monkeypatch: pytest.MonkeyPatch) -> None:
    """A commit made in the checkout just before the push goes neither on the base nor under the tag."""
    code, tag, head = _release_for_real(sample, monkeypatch, _WRITES, ("push", _COMMITTED_HERE))
    released = _commit(sample, SAMPLE_BASE, cwd=sample.origin)
    assert _commit(sample, tag, cwd=sample.origin) == _commit(sample, tag) == released
    assert _commit(sample, f"{released}~1") == head
    assert _commit(sample, "HEAD~1") == released  # the later commit stays here
    assert code == 0


@pytest.mark.parametrize("step", [_WRITES, "true\n"], ids=["wrote", "wrote-nothing"])
@pytest.mark.parametrize("before", ["add", "diff"])
def test_a_commit_that_slips_in_before_the_version_commit_publishes_nothing(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], step: str, before: str
) -> None:
    """After the last comparison with the approved commit: the version commit is made on it, or, when the step wrote
    nothing, or its files went in that commit, it is itself the one that would be published."""
    code, tag, head = _release_for_real(sample, monkeypatch, step, (before, _COMMITTED_HERE))
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"{SAMPLE_BASE} changed since the approved dry run; nothing was released"
    assert head in out["detail"]
    assert _commit(sample, SAMPLE_BASE, cwd=sample.origin) == head
    assert sample.git("tag", "--list", cwd=sample.origin).stdout == ""
    assert "unapproved" in out["state"]["unpushed"]
    # The release's own commit stays in the checkout, and the next dry run refuses it: the user is told.
    ours = f'"bump version to {tag.lstrip("v")}"'
    assert (
        (ours in out["detail"])
        == (ours.strip('"') in out["state"]["unpushed"])
        == (step == _WRITES and before == "add")
    )


def test_a_branch_switched_to_before_the_version_commit_is_named(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The version commit is then on that branch, which nothing else says."""
    switch = f"git switch -q -c topic\n{_COMMITTED_HERE}"
    code, tag, head = _release_for_real(sample, monkeypatch, _WRITES, ("add", switch))
    out = _out(capsys)
    assert code == 1
    assert out["error"] == f"{SAMPLE_BASE} changed since the approved dry run; nothing was released"
    assert _commit(sample, SAMPLE_BASE, cwd=sample.origin) == head
    assert f'"bump version to {tag.lstrip("v")}"' in out["detail"]
    assert _commit(sample, "topic") in out["detail"] and "on topic" in out["detail"]


@pytest.mark.parametrize("case", ["signed", "fetched", "moved", "another"])
def test_the_local_tag_never_fails_a_release_that_origin_took(
    sample: Sample, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], case: str
) -> None:
    """The user signs their tags; another session fetched the new tag first, or moved this checkout; a tag of that name is at another commit
    here, which alone warns."""
    step = _WRITES
    if case == "signed":
        sample.git("config", "tag.gpgSign", "true")
        sample.git("config", "gpg.program", "false")
    elif case in ("fetched", "moved"):
        meanwhile = "fetch -q --tags origin" if case == "fetched" else "commit -q --allow-empty -m later"
        hook = sample.origin / "hooks" / "post-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text(
            f"#!/bin/sh\ngit show-ref --tags -q || exit 0\nunset GIT_DIR\ngit -C '{sample.main}' {meanwhile}\n",
            encoding="utf-8",
        )
        hook.chmod(0o755)
    else:
        step += 'git tag "v$1"\n'
    code, tag, head = _release_for_real(sample, monkeypatch, step)
    captured = capsys.readouterr()
    assert code == 0
    assert json.loads(captured.out)["checks"]["tag_on_origin"] is True
    released = _commit(sample, tag, cwd=sample.origin)
    assert _commit(sample, f"{released}~1") == head
    assert _commit(sample, tag) == (head if case == "another" else released)
    assert (f"warning: {tag} is published, but" in captured.err) == (case == "another")


# --------------------------------------------------------------------------- #
# The project's base and release step, the brick release.sh
# --------------------------------------------------------------------------- #


def test_the_release_is_refused_off_the_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The branch checked is the setting ``base_branch``; ``main`` is refused when the base is ``trunk``."""
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA], branch="main") == 1
    assert _out(capsys)["error"] == f"Must be on {SAMPLE_BASE} branch, currently on main"
    assert ("pull",) not in repo.calls
    assert _step_runs(tmp_path) == []
    assert _published(repo) == []


def test_no_release_step_is_refused_before_the_pull(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Exit 1, the detail naming the brick; nothing pulled."""
    write_settings(tmp_path, {"base_branch": SAMPLE_BASE})
    repo = FakeRepo()
    assert _run(monkeypatch, tmp_path, repo, ["--tag", "v1", "--head", _SHA]) == 1
    out = _out(capsys)
    assert out["error"] == "no release step"
    assert str(tmp_path / "scripts/project/release.sh") in out["detail"]
    assert repo.calls == []


def test_a_failed_step_commits_and_tags_nothing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The step's error, its exit code and output in the detail, the state; no add, no commit, no tag."""
    _project(tmp_path, status=4)
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 1
    out = _out(capsys)
    assert out["error"] == "the release step failed"
    assert "exit 4" in out["detail"]
    assert "the step says out" in out["detail"]
    assert "the step says err" in out["detail"]
    assert out["tag"] == tag
    assert set(out["state"]) == {"status", "unpushed", "local_tag", "remote_tag"}
    assert ("log", "--oneline", f"origin/{SAMPLE_BASE}..{SAMPLE_BASE}") in repo.calls
    assert _published(repo) == []


def test_a_step_that_cannot_start_is_a_failed_step(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project(tmp_path)
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    monkeypatch.setenv("PATH", str(tmp_path))  # no bash
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 1
    assert _out(capsys)["error"] == "the release step failed"
    assert _published(repo) == []


@pytest.mark.real_task_base
@pytest.mark.real_task_names
@pytest.mark.parametrize("argv", [["--tag", "v1", "--head", _SHA], ["--state", "v1"]], ids=["release", "state"])
def test_bad_settings_stop_the_release_with_exit_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    """``bad project settings`` naming the file, before the pull; the stop every script prints, its line on stderr too.
    The base is checked as every other reader of it does (``task_base.setting``)."""
    _project(tmp_path)
    path = write_settings(tmp_path, {"project_prefix": "SMP", "base_branch": "SMP_12"})
    repo = FakeRepo()
    assert _run(monkeypatch, tmp_path, repo, argv) == 2
    captured = capsys.readouterr()
    out = json.loads(captured.out)
    assert out["error"] == "bad project settings"
    assert out["detail"].startswith(str(path))
    assert "shaped like a task branch" in out["detail"]
    assert captured.err.startswith(f"error: bad project settings: {path}")
    assert repo.calls == []


# --------------------------------------------------------------------------- #
# The release step's dry run, the brick release_dry_run.sh
# --------------------------------------------------------------------------- #

_DRY_RUN_LOG = "dry_run.log"


def _dry_run_brick(main: Path, body: str) -> Path:
    """The project's dry-run brick, which records its directory and its arguments, then runs ``body``."""
    return write_brick(main, "release_dry_run.sh", f"{_LOG.format(log=_DRY_RUN_LOG)}\n{body}")


def test_the_dry_run_shows_what_the_release_step_will_do(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """The brick is given the version, from the main checkout; its stdout then stderr, stripped, are ``release_step``;
    nothing is committed, tagged or pushed, and the release step does not run."""
    _project(tmp_path)
    _dry_run_brick(tmp_path, 'echo "  the step will run its checks  "\necho "it takes a while" >&2')
    repo = FakeRepo()
    assert _run(monkeypatch, tmp_path, repo, ["--dry-run"]) == 0
    out = json.loads(capfd.readouterr().out)
    assert out["release_step"] == "the step will run its checks\nit takes a while"
    assert set(out) == {"dry_run", "tag", "version", "head", "release_step"}
    assert _step_runs(tmp_path, _DRY_RUN_LOG) == [[str(tmp_path), out["version"]]]
    assert _step_runs(tmp_path) == []
    assert _published(repo) == []


@pytest.mark.parametrize("brick", [None, "echo '   '\necho '' >&2"], ids=["no-brick", "blanks"])
def test_a_dry_run_with_nothing_to_say_has_no_release_step(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str], brick: str | None
) -> None:
    """No brick, or one that prints nothing but blanks: the dry run's JSON is the one it had."""
    _project(tmp_path)
    if brick is not None:
        _dry_run_brick(tmp_path, brick)
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"]) == 0
    assert set(json.loads(capfd.readouterr().out)) == {"dry_run", "tag", "version", "head"}


def test_a_release_step_that_would_refuse_stops_the_dry_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """Exit 1: its output is the detail, and stdout is one JSON object whatever the brick printed."""
    _project(tmp_path)
    _dry_run_brick(tmp_path, 'echo "the step would refuse: a reason"\necho "how to fix it" >&2\nexit 1')
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"]) == 1
    out = json.loads(capfd.readouterr().out)
    assert out == {"error": "the release step would refuse", "detail": "the step would refuse: a reason\nhow to fix it"}


@pytest.mark.parametrize(
    ("status", "error", "detail"),
    [
        (2, "the release step's dry run failed", "release_dry_run.sh failed (exit 2): it says why"),
        (3, "the release step would refuse", "it says why"),
    ],
)
def test_the_dry_run_brick_s_exit_code_says_which_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capfd: pytest.CaptureFixture[str],
    status: int,
    error: str,
    detail: str,
) -> None:
    """2 is a dry run that could not run; any code but 0 and 2 counts as 1, the step would refuse."""
    _project(tmp_path)
    _dry_run_brick(tmp_path, f'echo "it says why"\nexit {status}')
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"]) == 1
    out = json.loads(capfd.readouterr().out)
    assert out["error"] == error
    assert out["detail"].endswith(detail)


def test_a_silent_refusal_names_the_brick_and_its_exit_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    """A brick that refuses and prints nothing: the user is still told which file refused, and how."""
    _project(tmp_path)
    brick = _dry_run_brick(tmp_path, "exit 1")
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"]) == 1
    out = json.loads(capfd.readouterr().out)
    assert out == {"error": "the release step would refuse", "detail": f"{brick} failed (exit 1)"}


def test_a_dry_run_brick_that_cannot_start_fails_the_dry_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _project(tmp_path)
    brick = _dry_run_brick(tmp_path, "true")
    monkeypatch.setenv("PATH", str(tmp_path))  # no bash
    assert _run(monkeypatch, tmp_path, FakeRepo(), ["--dry-run"]) == 1
    out = _out(capsys)
    assert out["error"] == "the release step's dry run failed"
    assert out["detail"].startswith(f"{brick} could not run: ")


def test_the_real_run_never_starts_the_dry_run_brick(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The user approved what the dry run showed; the real run's step is the one that decides."""
    _project(tmp_path)
    _dry_run_brick(tmp_path, "exit 1")
    repo = FakeRepo()
    tag = _next_tag(monkeypatch, repo)
    assert _run(monkeypatch, tmp_path, repo, ["--tag", tag, "--head", _SHA]) == 0
    assert _out(capsys)["status"] == "released"
    assert _step_runs(tmp_path, _DRY_RUN_LOG) == []
    assert _step_runs(tmp_path) == [[str(tmp_path), tag.lstrip("v")]]


# --------------------------------------------------------------------------- #
# What a stopped release left: --state
# --------------------------------------------------------------------------- #


def test_the_state_of_a_stopped_release_is_read_without_changing_anything(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A release stopped by its time limit gives no JSON: ``--state`` reads what it left, on the base of the settings,
    and neither pulls, renders, runs a brick, commits, tags nor pushes."""
    _project(tmp_path)
    _dry_run_brick(tmp_path, "true")
    repo = FakeRepo()
    repo.answers[("status", "--short")] = (0, "M VERSION")
    repo.answers[("log", "--oneline", f"origin/{SAMPLE_BASE}..{SAMPLE_BASE}")] = (0, "abc bump version to 1")
    repo.answers[("tag", "--list", "v1")] = (0, "v1")
    repo.remote["refs/tags/v1"] = _SHA
    assert _run(monkeypatch, tmp_path, repo, ["--state", "v1"]) == 0
    assert _out(capsys) == {
        "tag": "v1",
        "state": {"status": "M VERSION", "unpushed": "abc bump version to 1", "local_tag": "v1", "remote_tag": _SHA},
    }
    assert {call[0] for call in repo.calls} == {"status", "log", "tag", "ls-remote"}
    assert ("tag", "v1") not in repo.calls
    assert _step_runs(tmp_path) == _step_runs(tmp_path, _DRY_RUN_LOG) == []


@pytest.mark.parametrize(
    ("unreachable", "remote_tag"),
    [(False, ""), (True, "unknown: GitHub could not be reached")],
    ids=["asked", "unknown"],
)
def test_a_tag_that_origin_cannot_be_asked_about_is_unknown_never_unpushed(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    unreachable: bool,
    remote_tag: str,
) -> None:
    """The user decides what to do by hand from ``remote_tag``: empty says the tag is not on origin, only when origin
    said so."""
    repo = FakeRepo()
    repo.unreachable = unreachable
    assert _run(monkeypatch, tmp_path, repo, ["--state", "v1"]) == 0
    assert _out(capsys)["state"]["remote_tag"] == remote_tag


# --------------------------------------------------------------------------- #
# What became of the publication: --wait
# --------------------------------------------------------------------------- #


def _a_run(state: str, name: str = "Release", **more: Any) -> dict[str, Any]:
    """A run of GitHub Actions: ended on ``state``, or in progress."""
    if state == "in_progress":
        return ci_run(name, state, **more)
    return ci_run(name, conclusion=state, **more)


class Publication:
    """GitHub and the time, for ``--wait``: ``gh`` gives readings in turn, then the last one for good — the runs
    of the tag, what is raised, or ``None`` for a failure. A run that holds a ``headSha`` is given for that commit
    only."""

    def __init__(self, repo: FakeRepo, capsys: pytest.CaptureFixture[str]) -> None:
        self.repo = repo
        self.capsys = capsys
        self.github = FakeGitHub()
        self.clock = Clock()

    @property
    def waited(self) -> float:
        """The time that the last wait spent, in seconds."""
        return sum(self.clock.sleeps)

    def wait(self, *readings: Any, tag: str = "v1") -> dict[str, Any]:
        """The answer of ``--wait <tag>``, which always exits 0."""
        import release

        failed = (1, "", "HTTP 502")
        self.github.answers = {"run list": [failed if reading is None else reading for reading in readings]}
        self.github.calls.clear()
        self.clock.sleeps.clear()
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(sys, "argv", ["release.py", "--wait", tag])
            assert release.main() == 0
        out = _out(self.capsys)
        assert set(out) == {"tag", "workflow", "runs", "expected", "without_run", "unread"}
        assert out["tag"] == tag
        return out


@pytest.fixture
def publication(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> Publication:
    """A project with no workflow file, whose tag ``v1`` is on origin."""
    import pr_ready  # type: ignore[import-not-found]
    import release

    repo = FakeRepo()
    repo.remote["refs/tags/v1"] = _SHA
    found = Publication(repo, capsys)
    monkeypatch.setattr(pr_ready, "run_gh", found.github.gh)
    monkeypatch.setattr(release, "monotonic", found.clock.now)
    monkeypatch.setattr(release, "sleep", found.clock.sleep)
    monkeypatch.setattr(release, "get_main_worktree", lambda: tmp_path)
    monkeypatch.setattr(release, "run_git", repo.git)
    return found


@pytest.mark.parametrize(
    ("states", "workflow"),
    [
        (["success"], "passed"),
        (["failure"], "failed"),
        (["cancelled"], "failed"),
        (["success", "failure"], "failed"),
        (["success", "skipped"], "passed"),
        (["skipped", "neutral"], "skipped"),
    ],
    ids=lambda value: value if isinstance(value, str) else "-".join(value),
)
def test_the_wait_ends_on_what_became_of_the_publication(
    publication: Publication, states: list[str], workflow: str
) -> None:
    """GitHub shows no run at first; the wait ends once each of them has."""
    runs = [_a_run(state, f"W{number}", number=number, workflow=number) for number, state in enumerate(states)]
    out = publication.wait([], [*runs[1:], _a_run("in_progress", "W0", workflow=0)], runs)
    assert out["workflow"] == workflow
    assert out["runs"] == [
        {"name": f"W{number}", "state": state, "url": f"https://ci/runs/{number}"}
        for number, state in enumerate(states)
    ]
    assert publication.waited == 30


def test_a_run_that_github_failed_to_start_is_a_failed_publication(publication: Publication) -> None:
    """GitHub gives it no name: its id names it."""
    out = publication.wait([_a_run("startup_failure", "", number=77)])
    assert out["workflow"] == "failed"
    assert out["runs"] == [{"name": "run 77", "state": "startup_failure", "url": "https://ci/runs/77"}]


def test_a_newer_run_of_the_workflow_replaces_the_older_one(publication: Publication) -> None:
    """The publication failed, and the user started its workflow again on the tag. A push and the creation of the tag
    are no such pair: they start one run each, and both count."""
    failed = _a_run("failure", number=1)
    again = _a_run("success", number=2, event="workflow_dispatch")
    out = publication.wait([again, failed])
    assert (out["workflow"], [run["url"] for run in out["runs"]]) == ("passed", ["https://ci/runs/2"])
    out = publication.wait([_a_run("success", number=2, event="create"), failed])
    assert (out["workflow"], len(out["runs"])) == ("failed", 2)


@pytest.mark.parametrize("origin", ["answers", "refuses", "hangs"])
def test_the_runs_of_another_commit_do_not_count(
    publication: Publication, monkeypatch: pytest.MonkeyPatch, origin: str
) -> None:
    """The tag was removed after a failure, and its name used again the same day. The commit is the one that origin has
    under the tag, or the one of the tag here when origin cannot be asked."""
    if origin != "answers":
        publication.repo.unreachable = True
        publication.repo.answers["rev-parse", "--quiet", "--verify", "refs/tags/v1^{commit}"] = (0, _SHA)
    if origin == "hangs":
        import release

        def run_git(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
            if args[0] == "ls-remote":
                raise subprocess.TimeoutExpired("git", 30)
            return publication.repo.git(args, check)

        monkeypatch.setattr(release, "run_git", run_git)
    old = {**_a_run("failure", number=1), "headSha": "b" * 40}
    out = publication.wait([old], [{**_a_run("success", number=2), "headSha": _SHA}, old])
    assert (out["workflow"], [run["url"] for run in out["runs"]]) == ("passed", ["https://ci/runs/2"])


def test_a_tag_whose_commit_is_not_known_gives_no_answer(publication: Publication) -> None:
    """Its runs could be another commit's."""
    publication.repo.unreachable = True
    out = publication.wait([_a_run("success")])
    assert (out["workflow"], publication.waited) == ("unavailable", 120)


HANGS = subprocess.TimeoutExpired("gh", 30)


@pytest.mark.parametrize(
    ("readings", "workflow", "waited"),
    [
        ([[]], "none", 120),
        ([None], "unavailable", 120),
        ([HANGS], "unavailable", 120),
        ([FileNotFoundError("gh")], "unavailable", 120),
        # An outage is no answer: "none" rests on a reading made once the two minutes have passed.
        ([[], [], *[None] * 7, []], "none", 135),
        ([[_a_run("in_progress")]], "pending", 3000),
        # A run seen is waited for through a short outage, not for ever.
        ([[_a_run("in_progress")], *[None] * 5, [_a_run("success")]], "passed", 90),
        ([[_a_run("in_progress")], None], "unavailable", 120),
    ],
    ids=["no-run", "gh-fails", "gh-hangs", "no-gh", "late-answer", "never-ends", "short-outage", "outage"],
)
def test_the_wait_gives_up(publication: Publication, readings: list[Any], workflow: str, waited: float) -> None:
    out = publication.wait(*readings)
    assert (out["workflow"], publication.waited) == (workflow, waited)
    if workflow == "pending":
        assert out["runs"] == [{"name": "Release", "state": "in_progress", "url": "https://ci/runs/1"}]


def test_a_call_of_gh_that_hangs_is_stopped(
    publication: Publication, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Else it would hold the wait until the command is killed, with no answer."""
    import pr_ready  # type: ignore[import-not-found]
    import release

    import utils  # type: ignore[import-not-found]

    gh = tmp_path / "bin" / "gh"
    gh.parent.mkdir()
    gh.write_text("#!/bin/sh\nexec sleep 60\n", encoding="utf-8")
    gh.chmod(0o755)
    monkeypatch.setenv("PATH", str(gh.parent), prepend=":")
    monkeypatch.setattr(pr_ready, "run_gh", utils.run_gh)
    monkeypatch.setattr(release, "GH_LIMIT_S", 0.05)
    monkeypatch.setattr(release, "NO_ANSWER_S", 15)  # two readings
    assert publication.wait([])["workflow"] == "unavailable"


def test_the_wait_finds_a_workflow_of_any_name(publication: Publication) -> None:
    """The project names its workflow file, and the event that starts it, as it wants."""
    publication.repo.remote["refs/tags/v2026.01.02.3"] = _SHA
    publication.wait([_a_run("success")], tag="v2026.01.02.3")
    [command] = publication.github.calls
    assert command[:5] == ["gh", "run", "list", "--branch", "v2026.01.02.3"]
    assert not {"--workflow", "--event"} & set(command)


_TAG = "v2026.01.02.3"
# The part ``on`` of a workflow file, by the name of the file: GitHub starts these on the tag...
_START = {
    "push-word": "push",
    "push-list": "[pull_request, push]",
    "push-any": "{push: }",
    "push-paths": "{push: {paths: ['src/**']}}",
    "create": "{create: }",
    "tags": "{push: {branches: [trunk], tags: ['v*']}}",
    "tags-back": "{push: {tags: ['v*', '!v2026**', 'v2026.01.*']}}",
    "tags-class": "{push: {tags: ['v[0-9]+.[0-9]+.[0-9]+.[0-9]+']}}",
    "tags-escape": "{push: {tags: ['v2?026\\.**']}}",
    "tags-ignore": "{push: {tags-ignore: ['w*', 'v2026']}}",
}
# ... and these not.
_NO_START = {
    "branches": "{push: {branches: ['**']}}",
    "branches-ignore": "{push: {branches-ignore: [x], paths: ['**']}}",
    "tags-other": "{push: {tags: ['release-*', 'v2026', 'V*']}}",
    "tags-aside": "{push: {tags: ['v*', '!v2026.*']}}",
    "tags-all-ignored": "{push: {tags-ignore: ['v*']}}",
    "other-events": "{pull_request: , workflow_dispatch: , release: {types: [published]}}",
}


def _workflows(sample: Sample, files: dict[str, str], tag: str) -> None:
    """The base holds these workflow files alone, and ``tag`` is on it."""
    directory = sample.main / ".github" / "workflows"
    sample.git("rm", "-rq", "--ignore-unmatch", ".github")
    directory.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        (directory / name).write_text(text, encoding="utf-8")
    sample.git("add", "-A")
    sample.git("commit", "-q", "--allow-empty", "-m", "the workflows")
    sample.git("tag", tag)
    sample.git("push", "-q", "origin", tag)


def _files(ons: dict[str, str]) -> dict[str, str]:
    return {f"{name}.yml": f"name: {name}\non: {on}\njobs: {{}}\n" for name, on in ons.items()}


@pytest.fixture
def real_files(publication: Publication, sample: Sample, monkeypatch: pytest.MonkeyPatch) -> Publication:
    """The workflow files are read with the real git, from the sample's main checkout."""
    import release

    import utils  # type: ignore[import-not-found]

    monkeypatch.setattr(release, "run_git", utils.run_git)
    monkeypatch.chdir(sample.main)
    return publication


def _paths(names: list[str]) -> list[str]:
    return sorted(f".github/workflows/{name}" for name in names)


def test_the_wait_says_whether_a_run_was_expected(real_files: Publication, sample: Sample) -> None:
    """No run ever shows. The files are read in the tagged commit, which GitHub reads, not in the checkout."""
    _workflows(sample, {**_files(_START | _NO_START), "other.yaml": "on: push\n", "notes.md": "on: push\n"}, _TAG)
    _workflows(sample, _files(_NO_START), "v2026.01.02.4")
    out = real_files.wait([], tag=_TAG)
    assert out["expected"] == _paths([*_files(_START), "other.yaml"])
    assert (out["workflow"], out["unread"]) == ("not started", [])
    assert out["without_run"] == out["expected"]
    out = real_files.wait([], tag="v2026.01.02.4")
    assert (out["workflow"], out["expected"], out["unread"]) == ("none", [], [])


def test_a_workflow_that_should_have_started_and_has_no_run_is_named(real_files: Publication, sample: Sample) -> None:
    """It may be disabled: another one that passed never hides it. GitHub gives a workflow with no name the path of its
    file, a run the title that its workflow gives (``run-name:``), and no name at all to some runs that it failed to
    start: such a run may be any of them."""
    files = {"publish.yml": "name: Publish\non: push\n", "tell.yml": "on: push\n", "ci.yml": "on: pull_request\n"}
    _workflows(sample, files, _TAG)
    published = _a_run("success", "Publish", workflow=1)
    told = _a_run("success", ".github/workflows/tell.yml", workflow=2)
    for runs, workflow, without in (
        ([published], "passed", ["tell.yml"]),
        ([published, told], "passed", []),
        ([_a_run("success", "Publish v1", workflow_name="Publish"), told], "passed", []),
        ([_a_run("failure", "Publish")], "failed", ["tell.yml"]),
        ([published, _a_run("startup_failure", "", workflow=2)], "failed", []),
    ):
        out = real_files.wait(runs, tag=_TAG)
        assert (out["workflow"], out["without_run"]) == (workflow, _paths(without))
        assert out["expected"] == _paths(["publish.yml", "tell.yml"])
    # GitHub gave no answer: that a run is not there is not known.
    out = real_files.wait(None, tag=_TAG)
    assert (out["workflow"], out["expected"], out["without_run"]) == ("unavailable", [], [])


def test_a_workflow_file_that_cannot_be_read_is_said(
    real_files: Publication, sample: Sample, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Whether a run was expected is then not known, and the answer is still given."""
    import harness_env  # type: ignore[import-not-found]

    broken = {
        "no-yaml.yml": "on: [push\n",
        "no-object.yml": "push\n",
        "no-on.yml": "jobs: {}\n",
        "odd-tags.yml": "on: {push: {tags: {a: b}}}\n",
        "odd-pattern.yml": "on: {push: {tags: ['+v']}}\n",
    }
    _workflows(sample, {**broken, "good.yml": "on: pull_request\n"}, "v1")
    out = real_files.wait([])
    assert (out["workflow"], out["expected"]) == ("none", [])
    assert [entry["file"] for entry in out["unread"]] == _paths(list(broken))
    assert all(entry["why"] for entry in out["unread"])

    out = real_files.wait([], tag="v404")
    assert (out["workflow"], [entry["file"] for entry in out["unread"]]) == ("none", [".github/workflows"])
    assert "v404" in out["unread"][0]["why"]

    monkeypatch.setattr(harness_env, "reach", lambda package: f"{package} is out of reach")
    out = real_files.wait([_a_run("success")])
    assert out["workflow"] == "passed"
    assert out["unread"] == [{"file": ".github/workflows", "why": "yaml is out of reach"}]


def test_the_workflow_files_never_change_the_watch(real_files: Publication, sample: Sample) -> None:
    """A file read wrongly changes the wording of the answer only: a run that shows late is waited for all the same."""
    _workflows(sample, _files(_NO_START), _TAG)
    late = [*[[]] * 4, [_a_run("in_progress")], [_a_run("success")]]
    assert real_files.wait(*late, tag=_TAG)["workflow"] == "passed"
    assert real_files.waited == 75
    assert real_files.wait([], tag=_TAG)["workflow"] == "none"
    assert real_files.waited == 120
