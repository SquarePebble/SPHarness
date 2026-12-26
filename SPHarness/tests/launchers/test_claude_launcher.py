"""Tests for ``SPHarness/scripts/launchers/claude.py`` ``build_payload``.

The phase pin and the launch of the next
phase's session and its record. No test starts a real session: the
launch tests fake ``subprocess.run``, and the conftest points the record
under a temporary directory.
"""

from __future__ import annotations

import json
import os
import re
import stat
import subprocess
from pathlib import Path

import pytest

from SPHarness.tests._conversation import ARRIVED, requested, says, sent
from SPHarness.tests._sample import SAMPLE_SETTINGS, Sample, make_sample
from SPHarness.tests.conftest import mark_file, write_conversation, write_settings


def test_is_worktree_semantics_are_not_containment(
    sample: Sample, sample_worktree: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``utils.is_worktree`` means "not the main checkout" — nothing more.

    Documented rather than fixed: the launcher is its only caller, and the
    containment property the pin needs is supplied by guard 2's
    ``.git``-is-a-file check. Anything that reads the name as "is inside a
    worktree of this repo" is reading a claim the function never made.
    """
    import utils  # type: ignore[import-not-found]

    for checkout in (sample.main, sample_worktree):
        monkeypatch.chdir(checkout)
        assert utils.is_worktree(sample_worktree) is True
        assert utils.is_worktree(tmp_path) is True
        assert utils.is_worktree(str(sample.main)) is False


def test_manual_command_quotes_every_part() -> None:
    import shlex

    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    argv = claude_launcher.launch_argv("sph-test agent's-name", "SMP_1 sph-plan it's", "create-plan")
    line = claude_launcher.manual_command("/tmp/a dir", argv)
    assert line.startswith("cd '/tmp/a dir' && claude --bg")
    assert shlex.split(line) == ["cd", "/tmp/a dir", "&&", *argv]


# --------------------------------------------------------------------------- #
# The per-worktree GUI phase pin.
#
# ``build_payload`` writes ``{"agent": "sph-<phase>"}`` into
# ``<work_dir>/.claude/settings.local.json`` so a Claude Code **GUI**
# session opened on the worktree boots as the phase orchestrator (the GUI
# has no ``--agent`` flag). The write is guarded, in this order:
#
#   1. the phase agent file exists at
#      ``<work_dir>/.claude/agents/<agent>.md``  (pure filesystem check —
#      short-circuits before any subprocess)
#   2. ``work_dir`` is a **linked git worktree**: its ``.git`` must be a
#      *file* (``gitdir: …``), and it must not be the main checkout
#
# **Isolation invariant**: each guard *independently* rejects a throwaway
# path, so no test writes into a real directory. Guard 2 needs its
# ``.git``-is-a-file check for that: a bare ``utils.is_worktree`` means "is
# not the main checkout" and accepts any throwaway path. The two guards are
# held by ``test_skips_when_agent_file_absent`` and
# ``test_second_clone_is_not_pinned``.
# --------------------------------------------------------------------------- #


SETTINGS_REL = Path(".claude") / "settings.local.json"


@pytest.fixture
def in_sample(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> Sample:
    """The test runs in a sample's main checkout, as the launcher does in its project.

    Guard 2's ``utils.is_worktree`` finds the main checkout from the process's
    working directory: outside any repository it answers ``False`` whatever the
    work directory, so a test there would not see guard 2's ``.git``-is-a-file
    check. The work directory stays the ``_fake_worktree`` stub, outside the sample.
    """
    sample = make_sample(tmp_path_factory.mktemp("sample"), monkeypatch)
    monkeypatch.chdir(sample.main)
    return sample


def _fake_worktree(tmp_path: Path, agent: str = "sph-create-plan") -> Path:
    """Return ``tmp_path`` prepared as a linked worktree holding ``<agent>.md``.

    A *linked* git worktree's ``.git`` is a FILE containing a ``gitdir:``
    pointer (the main checkout's — and any second clone's — is a
    directory). Guard 2 checks exactly that, so the stub has to carry it.
    """
    agents_dir = tmp_path / ".claude" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    (agents_dir / f"{agent}.md").write_text("# stub agent body\n")
    (tmp_path / ".git").write_text(f"gitdir: {tmp_path}/../.git/worktrees/stub\n")
    return tmp_path


def _tmp_siblings(work_dir: Path) -> list[Path]:
    """Return any surviving atomic-write temp siblings of the settings file."""
    return sorted((work_dir / ".claude").glob("settings.local.json.*.tmp"))


def _settings(work_dir: Path) -> dict:
    return json.loads((work_dir / SETTINGS_REL).read_text(encoding="utf-8"))


@pytest.mark.usefixtures("in_sample")
def test_writes_agent_key_into_new_settings_file(tmp_path: Path) -> None:
    """No settings file yet → one is created, its owner's only, with the phase's two keys; the pin is reported."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["agent"] == "sph-create-plan"
    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir) == {"agent": "sph-create-plan", "effortLevel": "high"}
    # A later writer keeps the mode it finds, and the file may come to hold a token.
    assert stat.S_IMODE((work_dir / SETTINGS_REL).stat().st_mode) == 0o600
    # The atomic-write temp sibling must not survive the call. The name
    # carries the writer's PID, so glob for it.
    assert _tmp_siblings(work_dir) == []


@pytest.mark.usefixtures("in_sample")
def test_merges_and_preserves_existing_keys(tmp_path: Path) -> None:
    """Every other top-level key in the user's local settings survives."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    (work_dir / SETTINGS_REL).write_text(
        json.dumps({"permissions": {"allow": ["Bash(git status)"]}, "model": "opus"}),
        encoding="utf-8",
    )

    claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert _settings(work_dir) == {
        "permissions": {"allow": ["Bash(git status)"]},
        "model": "opus",
        "agent": "sph-create-plan",
        "effortLevel": "high",
    }


def test_skips_when_destination_is_main_checkout(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Guard 2: the main checkout is never pinned (``--no-worktree``, release)."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    # Patch the name imported INTO the launcher module, not utils'.
    monkeypatch.setattr(claude_launcher, "is_worktree", lambda _work_dir: False)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["agent"] == "sph-create-plan"
    assert not (work_dir / SETTINGS_REL).exists()


def test_skips_when_agent_file_absent(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Guard 1: no ``<agent>.md`` in the destination → nothing is written.

    A pin naming an agent that doesn't exist there would fall back to the
    default agent *silently* and the GUI shows no agent name — worse than
    no pin at all. The skip is reported, on stderr only (stdout carries the
    JSON), and the payload still names the phase's model.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    payload = claude_launcher.build_payload(
        str(tmp_path),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["agent"] == "sph-create-plan"
    assert payload["phase_agent_pinned"] is False
    assert payload["phase_model"] == _model("deep")
    assert not (tmp_path / SETTINGS_REL).exists()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "warning:" in captured.err and "sph-create-plan" in captured.err


# --------------------------------------------------------------------------- #
# A settings file we cannot parse is LEFT ALONE.
#
# The launcher used to rebuild it and keep a `.bak`. Three defects in a
# row came out of that safety net (a mode leak, a recoverability claim that
# could be false, and a read-only target producing an EMPTY backup while the
# original was discarded). The destructive path is gone:
# warn, write nothing, report `phase_agent_pinned: False`. The only cost is
# an unpinned worktree whose settings file is corrupt: `--agent` covers the
# agent of a launched session, whose context limit is then missing or an old
# one. It is strictly better than destroying the user's `permissions.allow`
# list.
#
# One case for each way to the conclusion: it does not parse, or it parses to
# something else than an object.
# --------------------------------------------------------------------------- #


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize(
    ("name", "body"),
    [
        ("corrupt", "{not json at all"),
        ("non_object_list", "[1, 2]"),
    ],
)
def test_unparseable_settings_are_left_untouched_and_pin_skipped(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    name: str,
    body: str,
) -> None:
    """An unusable body: bytes preserved, a warning on stderr only, no pin, no `.bak`."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    target = work_dir / SETTINGS_REL
    target.write_text(body, encoding="utf-8")
    before = target.read_bytes()

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False, name
    assert target.read_bytes() == before, f"{name}: the user's bytes changed"
    captured = capsys.readouterr()
    assert captured.out == "", name
    assert "warning:" in captured.err, name
    assert not list((work_dir / ".claude").glob("*.bak")), (
        f"{name}: a .bak was created — Option B removed the backup path, and "
        f"a backup implies a rebuild that no longer happens"
    )


@pytest.mark.usefixtures("in_sample")
def test_bom_prefixed_settings_are_parsed_and_merged(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A UTF-8 BOM is not corruption — parse it and merge normally.

    A BOM'd `settings.local.json` is perfectly valid JSON to most editors,
    and several write one by default on Windows. Decoding as plain
    ``utf-8`` leaves the BOM in the string, ``json.loads`` rejects it, and
    the launcher, which refuses a file it cannot parse, would skip the
    worktree **permanently** — every future handoff re-reads the same file and
    re-refuses. ``utf-8-sig`` strips a leading BOM and is a no-op without
    one, so it is the correct codec for both.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    (work_dir / SETTINGS_REL).write_text(
        '\ufeff{"model": "opus"}',
        encoding="utf-8",
    )

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir) == {
        "model": "opus",
        "agent": "sph-create-plan",
        "effortLevel": "high",
    }
    assert "warning:" not in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# The pin writer's failure behaviour.
#
# What the writer guarantees, and what each test below holds it to:
#
# * A file it cannot read or cannot parse as a JSON object is **left
#   byte-identical** and the pin is skipped, with a warning naming the file
#   and the remedy. There is no rebuild and no backup.
# * A symlink at the pin file, at ``.claude``, or at the temp sibling is
#   refused outright. Those are the three paths the writer touches, so with
#   all three refused the writes stay inside ``work_dir/.claude``.
# * The result is reported as ``phase_agent_pinned``; every skip path warns
#   on stderr, and none of them can break the handoff.
# * The publish is atomic (temp sibling + ``os.replace``): the temp name
#   carries the PID, its cleanup is suppressed, the target's mode is
#   carried over, and a fresh file is created ``0o600``.
# * A re-read immediately before the publish shrinks the race against a
#   live Claude Code session rewriting the same file.
#
# There is no `.bak` and no rebuild of the file.
# --------------------------------------------------------------------------- #


@pytest.mark.usefixtures("in_sample")
def test_read_oserror_does_not_write(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A file we cannot READ is a file we must not replace.

    ``EACCES`` / ``EINTR`` / a lock / ``EIO`` on a network mount are
    transient conditions; treating them like corrupt JSON would replace a
    still-valid file — and this file carries the user's ``permissions``
    decisions (see ``test_merges_and_preserves_existing_keys``).

    ``read_bytes`` is the patch target because the reader takes bytes and
    decodes separately: ``UnicodeDecodeError`` is a ``ValueError``, not an
    ``OSError``. Both now end in the same place — leave the file alone and
    skip the pin — but only ``OSError`` is the transient case, so the two
    keep distinct warning text.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    original = json.dumps({"permissions": {"allow": ["Bash(git status)"]}})
    (work_dir / SETTINGS_REL).write_text(original, encoding="utf-8")

    real_read_bytes = Path.read_bytes

    def _boom(self: Path) -> bytes:
        if self.name == "settings.local.json":
            raise PermissionError(13, "Permission denied")
        return real_read_bytes(self)

    monkeypatch.setattr(Path, "read_bytes", _boom)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False
    assert (work_dir / SETTINGS_REL).read_text(encoding="utf-8") == original
    assert "warning:" in capsys.readouterr().err


@pytest.mark.usefixtures("in_sample")
def test_write_failure_reports_unpinned_and_survives(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A temp that can be neither written nor deleted: a warning, no pin, and the hand-off goes on."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    real_write_text = Path.write_text

    def _boom(self: Path, *args: object, **kwargs: object) -> int:
        if self.name.startswith("settings.local.json"):
            raise OSError(28, "No space left on device")
        return real_write_text(  # type: ignore[return-value]
            self,
            *args,
            **kwargs,  # type: ignore[arg-type]
        )

    def _no_unlink(self: Path, *_args: object, **_kwargs: object) -> None:
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(Path, "write_text", _boom)
    monkeypatch.setattr(Path, "unlink", _no_unlink)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    # The handoff itself survives — the manual command is still built.
    assert payload["phase_agent_pinned"] is False
    assert payload["message"].startswith("Not started.")
    assert not (work_dir / SETTINGS_REL).exists()
    assert "warning:" in capsys.readouterr().err


@pytest.mark.usefixtures("in_sample")
def test_reread_before_replace_preserves_late_key(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A key that appears after the first read still survives the publish.

    The handoff normally runs from *inside* a live Claude Code session on
    the same worktree, and the app owns this file too. A read-modify-write
    with no re-read loses whatever the app wrote in between. The re-read
    immediately before ``os.replace`` shrinks — it does not close — that
    window; the residual race is documented in ``harness.md``'s Traps.

    The simulation hooks the temp write, which happens between the first
    read and the publish.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    target = work_dir / SETTINGS_REL
    target.write_text(json.dumps({"model": "opus"}), encoding="utf-8")

    real_write_text = Path.write_text
    fired: list[str] = []

    def _late_writer(self: Path, *args: object, **kwargs: object) -> int:
        if self.name.endswith(".tmp") and not fired:
            fired.append(self.name)
            # The live session lands a permission decision right here —
            # after our first read, before the pre-publish re-read.
            real_write_text(
                target,
                json.dumps(
                    {"model": "opus", "permissions": {"allow": ["Bash(ls)"]}},
                ),
                encoding="utf-8",
            )
        return real_write_text(  # type: ignore[return-value]
            self,
            *args,
            **kwargs,  # type: ignore[arg-type]
        )

    monkeypatch.setattr(Path, "write_text", _late_writer)

    claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert fired, "the temp write never happened — the simulation is vacuous"
    assert _settings(work_dir) == {
        "model": "opus",
        "permissions": {"allow": ["Bash(ls)"]},
        "agent": "sph-create-plan",
        "effortLevel": "high",
    }


@pytest.mark.usefixtures("in_sample")
def test_file_mode_is_preserved_across_replace(tmp_path: Path) -> None:
    """The published pin keeps the mode the user chose.

    ``os.replace`` keeps the *temp's* mode, so without ``shutil.copymode`` a
    user who tightened the file (it can carry an ``env`` block with a token)
    would have it republished world-readable. ``0o640`` under a umask of
    ``022`` is neither the mode of a new file (``0o600``) nor the one
    ``write_text`` gives the temp (``0o644``): only a copy of the mode passes.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    target = work_dir / SETTINGS_REL
    target.write_text(json.dumps({"model": "opus"}), encoding="utf-8")
    target.chmod(0o640)

    previous_umask = os.umask(0o022)
    try:
        payload = claude_launcher.build_payload(
            str(work_dir),
            311,
            "Title",
            next_cmd="create-plan",
        )
    finally:
        os.umask(previous_umask)

    # Published: the mode below is the new file's, not an untouched original's.
    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir)["agent"] == "sph-create-plan"
    assert stat.S_IMODE(target.stat().st_mode) == 0o640


@pytest.mark.usefixtures("in_sample")
def test_second_clone_is_not_pinned(tmp_path: Path) -> None:
    """A second full clone is a main checkout — guard 2 must reject it.

    ``utils.is_worktree`` cannot see this: ``get_main_worktree()`` takes no
    ``cwd``, so run from a cwd inside a different repo it reports the other
    repo's root, and the clone (or even the project's own main checkout)
    compares unequal → ``True``. A clone's ``.git`` is a *directory*, which
    is what guard 2 now checks.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    (work_dir / ".git").unlink()
    (work_dir / ".git").mkdir()

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False
    assert not (work_dir / SETTINGS_REL).exists()


# --------------------------------------------------------------------------- #
# Refusals and permissions.
#
# The three symlinks the writer refuses (the pin file, its temp, the
# ``.claude`` directory), and a mode that cannot be set.
# --------------------------------------------------------------------------- #


@pytest.mark.usefixtures("in_sample")
def test_symlinked_target_is_refused_not_followed(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A symlinked pin file is refused, not resolved.

    An earlier version followed the link with ``target.resolve()`` and never
    re-applied the containment guard, so every write destination became
    arbitrary: the pin, its temp and its `.bak` could land in
    ``~/.claude/settings.json`` (user scope — every project, every headless
    run) or in the **main checkout**, which `harness.md` simultaneously
    promises is never pinned. Refusing keeps guard 2's invariant
    unconditional: every destination is a literal path inside
    ``work_dir/.claude``.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    shared = tmp_path / "shared-settings.json"
    original = json.dumps({"model": "opus"})
    shared.write_text(original, encoding="utf-8")
    link = work_dir / SETTINGS_REL
    link.symlink_to(shared)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False
    assert link.is_symlink(), "the link itself must be left alone"
    assert shared.read_text(encoding="utf-8") == original, "the link's target was written through"
    err = capsys.readouterr().err
    assert "warning:" in err and "symlink" in err, f"the refusal must be observable on stderr; got: {err!r}"
    # Nothing may be written beside EITHER end of the link.
    assert not list((work_dir / ".claude").glob("settings.local.json.*"))
    assert not list(tmp_path.glob("shared-settings.json.*"))


@pytest.mark.usefixtures("in_sample")
def test_symlinked_temp_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A symlink at the **temp** name is refused too.

    The refusal covered ``.claude`` and the pin file but not the temp, and
    ``Path.write_text`` follows symlinks. Reachable without contrivance:
    ``.gitignore`` itself documents that a ``SIGKILL`` or OOM kill can leave
    a temp behind, and the name is PID-derived, so a reused PID lands on it.

    The consequence was the worst of the round: the merged settings — an
    ``env`` token included — were written **outside the worktree**,
    ``os.replace`` then renamed the *link* onto ``settings.local.json``, the
    call reported ``phase_agent_pinned: True``, and every later handoff hit
    the pin-file refusal, leaving the worktree permanently unpinnable.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    target = work_dir / SETTINGS_REL
    target.write_text(
        json.dumps({"env": {"TOKEN": "s3cr"}}),
        encoding="utf-8",
    )
    outside = tmp_path / "outside-the-worktree.json"
    outside.write_text("untouched\n", encoding="utf-8")
    # The temp name the writer will choose: PID-derived, same as the code.
    planted = work_dir / ".claude" / f"settings.local.json.{os.getpid()}.tmp"
    planted.symlink_to(outside)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False
    assert outside.read_text(encoding="utf-8") == "untouched\n", "the merged settings were written outside the worktree"
    assert not target.is_symlink(), "os.replace renamed the link onto the pin"
    assert "s3cr" in target.read_text(encoding="utf-8"), "the original settings should be untouched"
    err = capsys.readouterr().err
    assert "warning:" in err and "symlink" in err


@pytest.mark.usefixtures("in_sample")
def test_symlinked_claude_dir_is_refused(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A symlinked ``.claude`` **directory** is refused too.

    A refusal that checks only the pin file is not enough. With ``.claude``
    itself a link — pointing at the main checkout's ``.claude``, which is a
    plausible way to share one agents dir — guard 1 passes (the agent file
    is there), ``target.is_symlink()`` is ``False`` because the *file* is
    not a link, and the write lands in the **main checkout** while reporting
    ``phase_agent_pinned: True``. That directly falsifies `harness.md` →
    Traps, which promises the main checkout is never pinned. The same shape
    reaches ``~/.claude``.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    # A stand-in "main checkout" .claude, complete with the agent file so
    # guard 1 is satisfied through the link.
    shared = tmp_path / "main-checkout" / ".claude"
    (shared / "agents").mkdir(parents=True)
    (shared / "agents" / "sph-create-plan.md").write_text("# stub\n")
    existing = json.dumps({"permissions": {"allow": ["Bash(git status)"]}})
    (shared / "settings.local.json").write_text(existing, encoding="utf-8")

    work_dir = tmp_path / "wt"
    work_dir.mkdir()
    (work_dir / ".git").write_text("gitdir: /nowhere/.git/worktrees/wt\n")
    (work_dir / ".claude").symlink_to(shared)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is False
    assert (shared / "settings.local.json").read_text(encoding="utf-8") == (existing), (
        "the shared/main-checkout settings file was written through the link"
    )
    assert not list(shared.glob("settings.local.json.*")), "temp leaked"
    err = capsys.readouterr().err
    assert "warning:" in err and "symlink" in err, f"the refusal must be observable on stderr; got: {err!r}"


@pytest.mark.usefixtures("in_sample")
def test_mode_failure_still_publishes_the_pin(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A ``copymode`` failure degrades the mode, it does not refuse the pin.

    Without its own handler, an ``EPERM`` from ``shutil.copymode`` falls
    into the outer one and the pin is skipped —
    even though the content was already written and ``os.replace`` needs only
    directory permission. On a chmod-hostile mount (exFAT, CIFS ``noperm``,
    some Docker volumes) or a settings file owned by another uid, that makes
    the worktree unpinnable *forever*, and per `harness.md` Traps the
    resulting stale pin looks intentional.
    """
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    target = work_dir / SETTINGS_REL
    target.write_text(json.dumps({"model": "opus"}), encoding="utf-8")

    def _boom(*_args: object, **_kwargs: object) -> None:
        raise PermissionError(1, "Operation not permitted")

    monkeypatch.setattr(claude_launcher.shutil, "copymode", _boom)

    payload = claude_launcher.build_payload(
        str(work_dir),
        311,
        "Title",
        next_cmd="create-plan",
    )

    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir) == {
        "model": "opus",
        "agent": "sph-create-plan",
        "effortLevel": "high",
    }
    # The degrade must be OBSERVABLE. Silence here is
    # sticky — one failure publishes at ``0o666 & ~umask``, Claude Code may
    # then persist an ``env`` token into that same file, and every later
    # handoff copies the widened mode forward, so a transient failure would
    # leave a secrets-bearing file world-readable for good while reporting
    # success.
    err = capsys.readouterr().err
    assert "warning:" in err, f"the mode failure was silent; stderr: {err!r}"
    assert "mode" in err


# --------------------------------------------------------------------------- #
# The pin carries the phase's effortLevel, never ``model``
# --------------------------------------------------------------------------- #


@pytest.mark.usefixtures("in_sample")
def test_fast_phase_drops_stale_effort_level(tmp_path: Path) -> None:
    """``finish-task`` (``fast``) pins no ``effortLevel`` and removes a stale one,
    while foreign keys — including the user's own ``model`` — survive."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent="sph-finish-task")
    (work_dir / SETTINGS_REL).write_text(
        json.dumps(
            {
                "permissions": {"allow": ["Bash(ls)"]},
                "model": "fable",
                "agent": "sph-implement-task",
                "effortLevel": "medium",
            },
        ),
        encoding="utf-8",
    )
    payload = claude_launcher.build_payload(
        str(work_dir),
        358,
        "Title",
        next_cmd="finish-task",
    )
    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir) == {
        "permissions": {"allow": ["Bash(ls)"]},
        "model": "fable",
        "agent": "sph-finish-task",
    }


@pytest.mark.usefixtures("in_sample")
def test_fast_phase_without_prior_effort_level(tmp_path: Path) -> None:
    """Removing an absent ``effortLevel`` is a no-op, not an error."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent="sph-finish-task")
    claude_launcher.build_payload(str(work_dir), 358, "Title", next_cmd="finish-task")
    assert _settings(work_dir) == {"agent": "sph-finish-task"}


# --------------------------------------------------------------------------- #
# The pin carries the context limit of the long phases
# --------------------------------------------------------------------------- #


@pytest.mark.parametrize(
    "agent", ["sph-create-plan", "sph-diagnose-task", "sph-implement-task", "sph-implement-setup-task"]
)
def test_the_pin_holds_the_context_limit(
    sample: Sample, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch, agent: str
) -> None:
    monkeypatch.chdir(sample.main)
    write_settings(sample.main, {**SAMPLE_SETTINGS, "phase_context_limit": 600000})
    assert "Warning:" not in _pin(sample_worktree, agent)["message"]
    held = _settings(sample_worktree)
    assert (held["autoCompactWindow"], held["idleCompaction"]) == (600000, False)
    write_settings(sample.main, {"phase_context_limit": 450000}, "settings.local.json")
    _pin(sample_worktree, agent)
    held = _settings(sample_worktree)
    assert (held["autoCompactWindow"], held["idleCompaction"]) == (450000, False)


@pytest.mark.parametrize(
    ("agent", "tracked", "local", "refused"),
    [
        pytest.param("sph-finish-task", 600000, None, None, id="another-agent"),
        pytest.param("sph-create-plan", None, None, None, id="no-key"),
        pytest.param("sph-create-plan", 600000, {"phase_context_limit": False}, None, id="false-in-the-local-file"),
        pytest.param("sph-create-plan", "600k", None, "settings.json", id="refused"),
        pytest.param("sph-create-plan", 600000, "{not json", "settings.local.json", id="a-file-that-cannot-be-read"),
    ],
)
def test_the_pin_drops_the_context_limit(
    sample: Sample,
    sample_worktree: Path,
    monkeypatch: pytest.MonkeyPatch,
    agent: str,
    tracked: object,
    local: str | dict | None,
    refused: str | None,
) -> None:
    """The keys of an earlier hand-off go, every other key stays; only a setting that is refused is said, in the
    message, which the user is shown."""
    monkeypatch.chdir(sample.main)
    write_settings(
        sample.main, SAMPLE_SETTINGS if tracked is None else {**SAMPLE_SETTINGS, "phase_context_limit": tracked}
    )
    if local is not None:
        write_settings(sample.main, local, "settings.local.json")
    (sample_worktree / ".claude").mkdir(exist_ok=True)
    before = {"model": "x", "autoCompactWindow": 1000000, "idleCompaction": False}
    (sample_worktree / SETTINGS_REL).write_text(json.dumps(before), encoding="utf-8")
    payload = _pin(sample_worktree, agent)
    assert payload["phase_agent_pinned"] is True
    held = _settings(sample_worktree)
    held.pop("effortLevel", None)
    assert held == {"model": "x", "agent": agent}
    warned = [line for line in payload["message"].splitlines() if line.startswith("Warning:")]
    if refused is None:
        assert warned == []
    else:
        assert len(warned) == 1 and str(sample.main / ".sph" / refused) in warned[0]


def test_a_context_limit_that_cannot_be_written_is_said(
    sample: Sample, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worktree's file is damaged: it is left alone, the hand-off goes on, and its message names it."""
    monkeypatch.chdir(sample.main)
    write_settings(sample.main, {**SAMPLE_SETTINGS, "phase_context_limit": 600000})
    (sample_worktree / ".claude").mkdir(exist_ok=True)
    (sample_worktree / SETTINGS_REL).write_text("{not json", encoding="utf-8")
    payload = _pin(sample_worktree)
    assert (payload["phase_agent_pinned"], payload["launch_error"]) == (False, None)
    warned = [line for line in payload["message"].splitlines() if line.startswith("Warning:")]
    assert len(warned) == 1 and str(sample_worktree / SETTINGS_REL) in warned[0]


# --------------------------------------------------------------------------- #
# The payload names the Claude model the GUI user must pick.
#
# The GUI model picker decides the main session's model; neither frontmatter
# nor a settings ``model`` key overrides it. So the payload emits
# ``phase_model`` = ``models.model_for(resolve(lane, agent))``
# unconditionally, and the handoff prose names it in each GUI block.
# --------------------------------------------------------------------------- #


def _model(cls: str) -> str:
    import models  # type: ignore[import-not-found]

    return models.MODELS[cls]


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize(
    ("lane", "cls"),
    [("feature-product", "frontier"), (None, "deep")],
)
def test_payload_phase_model_follows_lane_class_even_when_rows_coincide(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    lane: str | None,
    cls: str,
) -> None:
    """Pin each class to a distinct sentinel and check
    ``create-plan`` resolves through the lane — independent of whether the
    real ``frontier`` and ``deep`` rows happen to share a model."""
    import models  # type: ignore[import-not-found]
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    monkeypatch.setitem(models.MODELS, "frontier", "sentinel-frontier")
    monkeypatch.setitem(models.MODELS, "deep", "sentinel-deep")
    work_dir = _fake_worktree(tmp_path)
    payload = claude_launcher.build_payload(str(work_dir), 367, "Title", next_cmd="create-plan", lane=lane)
    assert payload["phase_model"] == f"sentinel-{cls}"


def test_unknown_next_cmd_raises_before_anything_runs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """An unknown ``next_cmd`` raises ``ValueError`` before the pin is written or any command runs."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    ran: list[object] = []
    monkeypatch.setattr(claude_launcher.subprocess, "run", lambda cmd, *a, **k: ran.append(cmd))
    work_dir = _fake_worktree(tmp_path, agent="sph-create-plan")
    with pytest.raises(ValueError):
        claude_launcher.build_payload(
            str(work_dir),
            367,
            "Title",
            next_cmd="not-a-phase",
            lane="feature-factory",
        )
    assert not (work_dir / SETTINGS_REL).exists()
    assert ran == []


# --------------------------------------------------------------------------- #
# The launch of the next phase's session, and its record.
# --------------------------------------------------------------------------- #

_FULL_ID = "d689aff2-394c-4003-8f18-00aa9692ed24"


class _Claude:
    """A fake ``claude`` behind ``subprocess.run``: records each call, answers by sub-command.

    Every other command (git, through the shared ``subprocess`` module) runs
    for real. ``bg`` is what ``claude --bg`` does: a ``CompletedProcess`` or
    an exception to raise; by default it starts ``d689aff2``, or wakes the
    listed job whose session id it resumes, and prints that job's own id.
    ``agents`` is the ``claude agents --json`` list: a session that runs has a
    ``pid`` there. ``rm`` is what ``claude rm`` answers.
    """

    def __init__(
        self, monkeypatch: pytest.MonkeyPatch, *, bg: object = None, agents: object = None, stopped: object = None
    ) -> None:
        from launchers import claude as claude_launcher  # type: ignore[import-not-found]

        self.calls: list[tuple[list[str], dict]] = []
        self.bg = bg
        self.agents = (
            agents
            if agents is not None
            else [{"id": "d689aff2", "sessionId": _FULL_ID, "kind": "background", "pid": 4242}]
        )
        # What ``claude agents --json --all`` adds: the stopped jobs.
        self.stopped = stopped if stopped is not None else []
        self.on_bg = None
        self.rm = _proc(0)
        real_run = claude_launcher.subprocess.run

        def fake_run(cmd, *args, **kwargs):
            if not (isinstance(cmd, list) and cmd[:1] == ["claude"]):
                return real_run(cmd, *args, **kwargs)
            self.calls.append((list(cmd), kwargs))
            if cmd[1] == "--bg":
                if self.on_bg is not None:
                    self.on_bg()
                if isinstance(self.bg, BaseException):
                    raise self.bg
                return self.bg if self.bg is not None else self._backgrounded(cmd)
            if cmd[1] == "rm":
                return self.rm
            if cmd[1:] == ["agents", "--json"]:
                return _proc(0, stdout=json.dumps(self.agents))
            if cmd[1:] == ["agents", "--json", "--all"]:
                listed = self.agents if isinstance(self.agents, list) else []
                answer = self.stopped if isinstance(self.stopped, str) else json.dumps([*listed, *self.stopped])
                return _proc(0, stdout=answer)
            raise AssertionError(f"unexpected claude call {cmd}")

        monkeypatch.setattr(claude_launcher.subprocess, "run", fake_run)

    def _backgrounded(self, cmd: list[str]) -> subprocess.CompletedProcess[str]:
        listed = [*(self.agents if isinstance(self.agents, list) else []), *self.stopped]
        wakes = "--resume" in cmd and "-n" not in cmd
        woken = [job["id"] for job in listed if wakes and job["sessionId"] == cmd[cmd.index("--resume") + 1]]
        return _proc(0, stdout=f"backgrounded · {woken[0] if woken else 'd689aff2'} · SMP_466 sph-plan x\n")

    def bg_calls(self) -> list[tuple[list[str], dict]]:
        return [call for call in self.calls if call[0][1] == "--bg"]


def _proc(code: int, stdout: str = "", stderr: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(["claude"], code, stdout=stdout, stderr=stderr)


def _record(records: Path, issue: int) -> dict:
    return json.loads((records / f"SMP_{issue}.json").read_text(encoding="utf-8"))


def test_launch_runs_the_background_command_in_the_work_dir(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Exactly the launch command's argv, the work dir as cwd, stdin closed — from another directory."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path / "wt")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    fake = _Claude(monkeypatch)
    payload = claude_launcher.build_payload(
        str(work_dir),
        466,
        "Ignored title",
        next_cmd="/create-plan",
        short_name="import old recipes",
        launch=True,
    )
    [(argv, kwargs)] = fake.bg_calls()
    assert argv == [
        "claude",
        "--bg",
        "--agent",
        "sph-create-plan",
        "-n",
        "SMP_466 sph-plan import old recipes",
        "--remote-control",
        "SMP_466 sph-plan import old recipes",
        "Start the create-plan phase.",
    ]
    assert kwargs["cwd"] == str(work_dir)
    assert kwargs["stdin"] is subprocess.DEVNULL
    assert kwargs["timeout"] == 60
    assert set(payload) == {"agent", "phase_agent_pinned", "phase_model", "launch_error", "run", "message"}
    assert payload["launch_error"] is None
    assert payload["message"] == (
        'Started "SMP_466 sph-plan import old recipes" (session d689aff2). '
        "It is in the desktop app's sidebar and on the phone.\n"
        "In a terminal: claude attach d689aff2"
    )


def test_a_launch_is_recorded(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path) -> None:
    """Phase, short id, full session id and title are appended; the short name is stored."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _Claude(monkeypatch)
    claude_launcher.build_payload(
        str(tmp_path),
        466,
        "Weekly Menu printer paper sizes",
        next_cmd="implement-setup-task",
        launch=True,
    )
    assert _record(_record_under_tmp, 466) == {
        "short_name": "weekly menu printer",
        "sessions": [
            {
                "phase": "implement-setup-task",
                "id": "d689aff2",
                "session_id": _FULL_ID,
                "title": "SMP_466 sph-implem weekly menu printer",
            }
        ],
    }


@pytest.mark.parametrize(
    ("bg", "error"),
    [
        (None, "no directory"),
        (FileNotFoundError("claude"), "claude was not found"),
        (_proc(1, stdout="Usage…\n", stderr="error: unknown option '--bg'\n\n"), "error: unknown option '--bg'"),
        (_proc(2, stdout="first\nlast stdout line\n"), "last stdout line"),
        (_proc(3), "exit 3"),
        (subprocess.TimeoutExpired(cmd="claude", timeout=60), "timed out after 60 s"),
        (PermissionError(13, "Permission denied"), "Permission denied"),
        (_proc(0, stdout="\nsomething else\nmore\n"), "unexpected output: something else"),
    ],
)
def test_a_failed_launch_gives_the_manual_command(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    bg: object,
    error: str,
) -> None:
    """A failed launch is a ``launch_error`` and the fourth form; nothing is recorded."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = tmp_path / "missing" if bg is None else tmp_path
    fake = _Claude(monkeypatch, bg=bg if bg is not None else _proc(0, stdout="backgrounded · x"))
    payload = claude_launcher.build_payload(
        str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n", launch=True
    )
    assert payload["launch_error"] is not None and error in payload["launch_error"]
    argv = claude_launcher.launch_argv("sph-create-plan", "SMP_5 sph-plan s n", "create-plan")
    assert payload["message"] == (
        f"The session did not start: {payload['launch_error']}\n"
        "It may have started anyway: look for it with claude agents before starting it by hand.\n"
        "To start it by hand (such a session is not recorded: archiving it does not stop it):\n"
        f"  {claude_launcher.manual_command(str(work_dir), argv)}"
    )
    assert _record(_record_under_tmp, 5)["sessions"] == []
    if bg is None:
        assert fake.bg_calls() == []


@pytest.mark.usefixtures("in_sample")
def test_without_launch_nothing_is_started(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """No ``claude --bg``; the pin is written; the "Not started" form, a session of another directory left out."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    fake = _Claude(monkeypatch, agents=[_listed("SMP_5 sph-plan s n", tmp_path.parent)])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert [call for call, _ in fake.calls] == [["claude", "agents", "--json"]]
    assert payload["phase_agent_pinned"] is True
    assert _settings(work_dir)["agent"] == "sph-create-plan"
    assert payload["launch_error"] is None
    argv = claude_launcher.launch_argv("sph-create-plan", "SMP_5 sph-plan s n", "create-plan")
    assert payload["message"] == (
        "Not started. To start it by hand (such a session is not recorded: archiving it does not stop it):\n"
        f"  {claude_launcher.manual_command(str(work_dir), argv)}"
    )


def _listed(name: str, cwd: Path, **fields: object) -> dict:
    """An entry of ``claude agents --json``: a background session that runs, unless ``fields`` says otherwise."""
    return {
        "id": "d689aff2", "sessionId": _FULL_ID, "kind": "background", "name": name, "cwd": str(cwd), "pid": 4242,
        **fields,
    }  # fmt: skip


def _waiting(name: str, cwd: Path, **fields: object) -> dict:
    """An entry of ``claude agents --json`` that waits with no process: neither ``pid`` nor ``status``."""
    entry = _listed(name, cwd, **{"state": "blocked", **fields})
    del entry["pid"]
    return entry


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize("recorded", [True, False], ids=["recorded", "by-hand"])
def test_without_launch_a_phase_already_running_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, recorded: bool
) -> None:
    """Who prepares a phase to lead it must not start a second session of it: the one the pipeline recorded, and the
    one started by hand with the manual line, which only its name and its directory tell."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    if recorded:
        record = sessions.empty()
        sessions.add_session(record, phase="create-plan", id="d689aff2", session_id=None, title="SMP_5 sph-plan s n")
        sessions.save(_record_under_tmp / "SMP_5.json", record)
    _Claude(monkeypatch, agents=[_listed("renamed by the user" if recorded else "SMP_5 sph-plan s n", work_dir)])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert payload["message"].startswith('"SMP_5 sph-plan s n" is already running (session d689aff2).')
    assert payload["launch_error"] is None


@pytest.mark.usefixtures("in_sample")
def test_without_launch_another_session_of_the_worktree_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Each one is named, for the caller to look: the implementation that already works where a plan is prepared, with
    its phase, and a session opened in a terminal or in the app, which does not say its own. The session that runs
    the hand-off is left out."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "0c2847aa-own")
    entries = [
        _listed("the caller", work_dir, id=None, sessionId="0c2847aa-own", kind="interactive"),
        _listed("SMP_5 sph-implem s n", work_dir, id="0000aaaa", sessionId="0000aaaa-x"),
        _listed("a plan of mine", work_dir, id=None, kind="interactive"),
    ]
    _Claude(monkeypatch, agents=entries)
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert payload["message"].startswith("Not started.")
    implementation, mine = payload["message"].split("\nWarning: ")[1:]
    assert "sph-implem session" in implementation and "0000aaaa" in implementation
    assert '"a plan of mine"' in mine and _FULL_ID in mine
    assert "the caller" not in payload["message"]


@pytest.mark.usefixtures("in_sample")
def test_without_launch_a_session_below_the_worktree_is_seen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """One opened in a subdirectory commits in the same worktree; one whose worktree's name only starts the same
    does not."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    (work_dir / "docs").mkdir()
    link = tmp_path.parent / f"{tmp_path.name}-link"
    link.symlink_to(work_dir / "docs")
    beside = work_dir.with_name(f"{work_dir.name}0")
    beside.mkdir()
    fake = _Claude(monkeypatch, agents=[_listed("SMP_5 sph-plan s n", link)])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert "is already running (session d689aff2)" in payload["message"]
    fake.agents = [_listed("SMP_5 sph-plan s n", beside)]
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert payload["message"].startswith("Not started.") and "Warning" not in payload["message"]


@pytest.mark.usefixtures("in_sample")
def test_without_launch_an_unreadable_listing_is_said(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Never taken for "nothing is running"; no launch was tried, so no launch failed."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _Claude(monkeypatch, agents="not a list")
    payload = claude_launcher.build_payload(str(_fake_worktree(tmp_path)), 5, "T", next_cmd="create-plan")
    assert payload["launch_error"] is None
    assert payload["message"].startswith("Not started.")
    assert "\nWarning: the running sessions could not be read" in payload["message"]


@pytest.mark.usefixtures("in_sample")
def test_the_pin_is_written_before_the_launch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A session reads its pin when it starts, so the pin is there first."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent="sph-implement-task")
    fake = _Claude(monkeypatch)
    seen: list[str] = []
    fake.on_bg = lambda: seen.append(_settings(work_dir)["agent"])
    claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="implement-task", launch=True)
    assert seen == ["sph-implement-task"]


LEADER = "the epic of the greetings"


def _leader(monkeypatch: pytest.MonkeyPatch, **fields: object) -> dict:
    """The session that runs the hand-off, as ``claude agents --json`` lists it: one of the desktop app, with no short
    id."""
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "0c2847aa-own")
    return _listed(LEADER, Path("/elsewhere"), id=None, sessionId="0c2847aa-own", kind="interactive", **fields)


@pytest.mark.usefixtures("in_sample")
def test_a_led_phase_is_launched_with_the_address_of_the_one_that_leads_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    """Its first message makes it led, and names the session that ran the hand-off: what it asks comes back there."""
    import led_phase  # type: ignore[import-not-found]
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch), _listed("SMP_5 sph-diag s n", work_dir, id="0000aaaa")])
    payload = claude_launcher.build_payload(
        str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n", launch=True, led=True, model="claude-x"
    )
    assert payload["launch_error"] is None
    [(argv, kwargs)] = fake.bg_calls()
    assert (argv[-1], kwargs["cwd"]) == (
        f"[orchestrator] session {LEADER}\n\nStart the create-plan phase.",
        str(work_dir),
    )
    assert led_phase._LEADS.fullmatch(argv[-1].splitlines()[0])
    assert argv[argv.index("--model") + 1] == "claude-x"
    assert [entry["id"] for entry in _record(_record_under_tmp, 5)["sessions"]] == ["d689aff2"]
    # Kept for the sweep, which leaves it alone, and for the notice of an archive.
    assert sessions.leaders(_record_under_tmp) == {"d689aff2": {"leader": LEADER, "model": "claude-x"}}


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize(
    "why", ["no session", "not listed", "two of the name", "two of the name, one stopped", "unreadable"]
)
def test_a_led_phase_that_could_not_answer_is_not_launched(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, why: str
) -> None:
    """With no address that is its leader's alone, its questions would reach nobody, or another session. The message
    gives no line to start it by hand, which nobody would lead, and no launch was tried."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    mine = _leader(monkeypatch)
    listing: object = [mine]
    if why == "no session":
        monkeypatch.delenv("CLAUDE_CODE_SESSION_ID")
    elif why == "not listed":
        listing = []
    elif why == "two of the name":
        listing = [mine, {**mine, "sessionId": "another"}]
    elif why == "two of the name, one stopped":  # a message sent by that name may wake the other
        listing = [mine, _waiting(LEADER, Path("/elsewhere"), id="0000eeee", sessionId="another")]
    else:
        listing = "not a list"
    fake = _Claude(monkeypatch, agents=listing)
    payload = claude_launcher.build_payload(
        str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n", launch=True, led=True
    )
    assert fake.bg_calls() == []
    assert payload["launch_error"] and payload["launch_error"] in payload["message"]
    assert "claude --bg" not in payload["message"] and "may have started" not in payload["message"]


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize("short", ["d689aff2", None], ids=["background", "interactive"])
def test_a_led_phase_is_not_launched_beside_one_opened_by_hand(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, short: str | None
) -> None:
    """Both would commit in the worktree. One opened in the app or in a terminal has no short id: its full one names
    it, and ``claude rm``, which would not take it, is not proposed."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch), _listed("SMP_5 sph-plan by hand", work_dir, id=short)])
    payload = claude_launcher.build_payload(
        str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n", launch=True, led=True
    )
    assert fake.bg_calls() == [] and payload["launch_error"] is None
    assert f"is already running (session {short or _FULL_ID})" in payload["message"]
    assert ("claude rm" in payload["message"]) is (short is not None)


@pytest.mark.usefixtures("in_sample")
def test_a_led_launch_names_a_stopped_session_of_the_worktree_that_no_record_holds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Started by hand, then stopped by Claude Code while it waited for the user: it holds nothing back, and its
    question is not lost; one whose name does not say its phase too. One that the record holds, current or set aside,
    is no surprise."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    record = sessions.empty()
    sessions.add_session(
        record, phase="create-plan", id="0000aaaa", session_id="0000aaaa-x", title="SMP_5 sph-plan s n"
    )
    conversations("0000aaaa-x", _ENDED)
    record["earlier_sessions"] = [
        {"phase": "create-plan", "id": "0000bbbb", "session_id": "0000bbbb-x", "title": "SMP_5 sph-plan old"}
    ]
    sessions.save(_record_under_tmp / "SMP_5.json", record)
    recorded = [
        _waiting("SMP_5 sph-plan s n", work_dir, id="0000aaaa", sessionId="0000aaaa-x"),
        _waiting("SMP_5 sph-plan old", work_dir, id="0000bbbb", sessionId="0000bbbb-x"),
    ]
    by_hand = _waiting("SMP_5 sph-plan by hand", work_dir / "docs", id="0000cccc", sessionId="0000cccc-x")
    of_another_phase = _waiting("SMP_5 sph-implem s n", work_dir, id="0000dddd", sessionId="0000dddd-x")
    unknown = _waiting("a name of the user", work_dir, id="0000eeee", sessionId="0000eeee-x")
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch), *recorded, by_hand, of_another_phase, unknown])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", launch=True, led=True)
    assert len(fake.bg_calls()) == 1 and payload["launch_error"] is None
    assert payload["message"].startswith("Resumed ")
    named, other = [line for line in payload["message"].splitlines() if line.startswith("Warning: ")]
    assert '"SMP_5 sph-plan by hand"' in named and str(work_dir / "docs") in named
    assert "claude rm 0000cccc" in named
    assert '"a name of the user"' in other and "claude rm 0000eeee" in other


@pytest.mark.usefixtures("in_sample")
def test_without_launch_the_phases_own_stopped_session_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """The line to start the phase by hand starts a new session: the one that stopped, its conversation kept, would be
    forgotten with the question it may wait on. One whose conversation is gone has nothing to come back to."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    _stopped_record(_record_under_tmp)
    _Claude(monkeypatch, agents=[_waiting(_TITLE, work_dir, id="gone0000")])
    payload = claude_launcher.build_payload(str(work_dir), 6, "T", next_cmd="create-plan")
    assert payload["message"].startswith("Not started.") and "Warning: " not in payload["message"]
    conversations(_FULL_ID, _ENDED)
    payload = claude_launcher.build_payload(str(work_dir), 6, "T", next_cmd="create-plan")
    assert payload["message"].startswith("Not started.") and "claude --bg --agent sph-create-plan" in payload["message"]
    [warning] = [line for line in payload["message"].splitlines() if line.startswith("Warning: ")]
    assert _TITLE in warning and "gone0000" in warning
    # The whole command: the setup prints this message too, and takes no --launch.
    assert f"next_step.py --next-cmd create-plan --work-dir {work_dir} --issue 6" in warning
    assert "--launch --resume gone0000" in warning
    # One that leads the phase and ran it as it is would resume a phase that does not learn who leads it.
    assert "--led" in warning


@pytest.mark.usefixtures("in_sample")
def test_without_launch_a_phase_that_runs_beside_its_stopped_session_gives_one_answer(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Started again by hand, it runs: nothing starts, and the launch would refuse to resume the recorded session. That
    one is still named, since its conversation may hold a question."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    by_hand = _listed(_TITLE, work_dir, id="hand0000", sessionId="hand-full")
    _Claude(monkeypatch, agents=[_waiting(_TITLE, work_dir, id="gone0000"), by_hand])
    payload = claude_launcher.build_payload(str(work_dir), 6, "T", next_cmd="create-plan")
    assert payload["message"].startswith(f'"{_TITLE}" is already running (session hand0000)')
    [warning] = [line for line in payload["message"].splitlines() if line.startswith("Warning: ")]
    assert "gone0000" in warning and "conversation is kept" in warning
    assert "--resume" not in payload["message"] and "a new one" not in payload["message"]


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize("case", ["running", "refused", "failed"])
def test_a_stopped_session_that_no_record_holds_is_named_when_nothing_starts_too(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, case: str
) -> None:
    """A phase that already runs needs no other launch, which would say it."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    _stopped_record(_record_under_tmp)
    listed = [_leader(monkeypatch), _waiting("by hand", work_dir, id="0000cccc", sessionId="0000cccc-x")]
    if case == "running":
        listed.append(_listed(_TITLE, work_dir, id="gone0000"))
    elif case == "refused":
        listed.append({**listed[0], "sessionId": "another"})
    _Claude(monkeypatch, agents=listed, bg=_proc(1, stderr="boom\n"))
    payload = claude_launcher.build_payload(str(work_dir), 6, "T", next_cmd="create-plan", launch=True, led=True)
    opens = {"running": f'"{_TITLE}" is already running', "refused": "Not started: ", "failed": "The session did not"}
    assert payload["message"].startswith(opens[case])
    assert '"by hand" (session 0000cccc)' in payload["message"].split("\nWarning: ", 1)[1]


@pytest.mark.usefixtures("in_sample")
def test_a_led_launch_names_every_other_session_of_the_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    """The phase starts, and the one who leads hears of them: the plan that the pipeline recorded may still work."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent="sph-implement-task")
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="0000aaaa", session_id=None, title="SMP_5 sph-plan s n")
    sessions.save(_record_under_tmp / "SMP_5.json", record)
    plan, other = (_listed("SMP_5 sph-plan s n", work_dir, id="0000aaaa"), _listed("mine", work_dir, id=None))
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch), plan, other])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="implement-task", launch=True, led=True)
    assert len(fake.bg_calls()) == 1
    recorded, unknown = payload["message"].split("\nWarning: ")[1:]
    assert "sph-plan session" in recorded and "0000aaaa" in recorded
    assert '"mine"' in unknown
    # Once for the address, the sessions beside it and those of the record; once more for the new session's full id.
    assert [call for call, _ in fake.calls].count(["claude", "agents", "--json"]) == 2


def test_a_phase_already_running_is_not_started_twice(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    """A recorded session of this phase that is still listed is pointed to, not doubled."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    path = _record_under_tmp / "SMP_6.json"
    record = sessions.empty()
    record["short_name"] = "s n"
    sessions.add_session(record, phase="create-plan", id="old00000", session_id=None, title="SMP_6 sph-plan s n")
    sessions.add_session(
        record, phase="implement-task", id="d689aff2", session_id=_FULL_ID, title="SMP_6 sph-implem s n"
    )
    sessions.save(path, record)
    fake = _Claude(monkeypatch)
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="/implement-task", launch=True)
    assert fake.bg_calls() == []
    assert payload["launch_error"] is None
    assert payload["message"] == (
        '"SMP_6 sph-implem s n" is already running (session d689aff2). Open it and tell it to go on.\n'
        "If you archived it, it cannot be opened: remove it with claude rm d689aff2, then start it again."
    )
    assert len(_record(_record_under_tmp, 6)["sessions"]) == 2


def test_a_recorded_session_with_no_full_id_is_started_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    """With no conversation to resume, the phase starts again, and says why it did not resume."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="gone0000", session_id=None, title="SMP_6 sph-plan s n")
    sessions.save(_record_under_tmp / "SMP_6.json", record)
    fake = _Claude(monkeypatch)
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True)
    [(argv, _kwargs)] = fake.bg_calls()
    assert "--resume" not in argv
    assert [s["id"] for s in _record(_record_under_tmp, 6)["sessions"]] == ["gone0000", "d689aff2"]
    assert payload["message"].startswith('Started "SMP_6 sph-plan t" (session d689aff2).')
    assert payload["message"].endswith(
        '\nWarning: "SMP_6 sph-plan s n" (session gone0000) was not resumed: the record holds no id of its '
        "conversation."
    )


@pytest.mark.parametrize("where", ["no record path", "save fails"])
def test_a_session_started_but_not_recorded_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    where: str,
) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    if where == "no record path":
        monkeypatch.setattr(sessions, "record_path", lambda _w, _i: None)
    else:
        blocker = tmp_path / "blocker"
        blocker.write_text("x")
        monkeypatch.setattr(sessions, "record_path", lambda _w, _i: blocker / "SMP_1.json")
    _Claude(monkeypatch)
    payload = claude_launcher.build_payload(str(tmp_path), 1, "T", next_cmd="create-plan", launch=True)
    assert payload["launch_error"] is None
    assert payload["message"].endswith("Not recorded: archiving it does not stop it (claude rm d689aff2).")


@pytest.mark.parametrize(
    "answer",
    [
        FileNotFoundError("claude"),
        _proc(1, stderr="boom"),
        _proc(0, stdout="{not json"),
        _proc(0, stdout='{"id": "x"}'),
    ],
)
def test_listed_sessions_is_none_on_any_failure(monkeypatch: pytest.MonkeyPatch, answer: object) -> None:
    """A listing that cannot be read is ``None``, never taken for "nothing is running"."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    def fake_run(cmd, *a, **k):
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(claude_launcher.subprocess, "run", fake_run)
    assert claude_launcher.listed_sessions() is None


def test_listed_sessions_keeps_the_background_ones(monkeypatch: pytest.MonkeyPatch) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    entries = [
        {"kind": "interactive", "sessionId": "i-full"},
        {"id": "aaaa1111", "sessionId": "aaaa1111-full"},
        {"id": "bbbb2222"},
        "garbage",
    ]
    seen: dict = {}

    def fake_run(cmd, *a, **k):
        seen.update(cmd=cmd, **k)
        return _proc(0, stdout=json.dumps(entries))

    monkeypatch.setattr(claude_launcher.subprocess, "run", fake_run)
    assert claude_launcher.listed_sessions() == {"aaaa1111": "aaaa1111-full", "bbbb2222": None}
    assert seen["cmd"] == ["claude", "agents", "--json"]
    assert seen["stdin"] is subprocess.DEVNULL and seen["timeout"] == 30


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (_proc(0), None),
        (_proc(1, stdout="No session matching 'abcd1234'\n"), None),
        (_proc(1, stderr="No session matching 'abcd1234'\n"), None),
        (_proc(1, stderr="permission denied\n"), "permission denied"),
        (FileNotFoundError("claude"), "claude was not found"),
    ],
)
def test_remove_session(monkeypatch: pytest.MonkeyPatch, answer: object, expected: str | None) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    seen: dict = {}

    def fake_run(cmd, *a, **k):
        seen.update(cmd=cmd, **k)
        if isinstance(answer, BaseException):
            raise answer
        return answer

    monkeypatch.setattr(claude_launcher.subprocess, "run", fake_run)
    assert claude_launcher.remove_session("abcd1234") == expected
    assert seen["cmd"] == ["claude", "rm", "abcd1234"]
    assert seen["stdin"] is subprocess.DEVNULL


def test_a_phase_whose_listing_cannot_be_read_is_not_started(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    """A recorded session of this phase and an unreadable listing: nothing starts, a launch_error says why."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(record, phase="implement-task", id="d689aff2", session_id=None, title="SMP_6 sph-implem s n")
    sessions.save(_record_under_tmp / "SMP_6.json", record)
    fake = _Claude(monkeypatch, agents="not a list")
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="implement-task", launch=True)
    assert fake.bg_calls() == []
    assert payload["launch_error"] == (
        "the running sessions could not be read (claude agents --json), and a session of the task "
        "is recorded (d689aff2): not starting a second one"
    )
    assert payload["message"] == f"Not started: {payload['launch_error']}."


def test_an_unreadable_listing_after_the_launch_records_no_full_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _Claude(monkeypatch, agents="not a list")
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True)
    assert payload["launch_error"] is None
    assert _record(_record_under_tmp, 6)["sessions"][0]["session_id"] is None


def test_the_other_implement_phase_counts_as_running(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    """The guard compares phase words: implement-setup-task running blocks implement-task."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    sessions.add_session(
        record, phase="implement-setup-task", id="d689aff2", session_id=_FULL_ID, title="SMP_6 sph-implem s n"
    )
    sessions.save(_record_under_tmp / "SMP_6.json", record)
    fake = _Claude(monkeypatch)
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="implement-task", launch=True)
    assert fake.bg_calls() == []
    assert "is already running (session d689aff2)" in payload["message"]


def test_the_record_is_locked_during_the_launch(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
) -> None:
    """Load, launch and save run under the record's lock, so two hand-offs cannot both launch."""
    import fcntl

    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    fake = _Claude(monkeypatch)
    held: list[bool] = []

    def try_the_lock() -> None:
        with open(sessions.lock_path(_record_under_tmp / "SMP_6.json"), "a") as other:
            try:
                fcntl.flock(other, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                held.append(True)
            else:
                held.append(False)
                fcntl.flock(other, fcntl.LOCK_UN)

    fake.on_bg = try_the_lock
    claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True)
    assert held == [True]


@pytest.mark.parametrize("content", ["{truncated", '{"short_name": "x", "sessions": [{"phase": "create-plan"}]}'])
def test_a_record_that_cannot_be_used_starts_nothing_and_is_kept(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, content: str
) -> None:
    """The sessions that it names may still work: none starts beside them, and what it holds is not lost. Without a
    launch, the one who prepares the phase is told the same."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    path = _record_under_tmp / "SMP_6.json"
    path.write_text(content, encoding="utf-8")
    fake = _Claude(monkeypatch)
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True)
    assert _changes(fake) == []
    assert str(path) in payload["launch_error"]
    assert payload["message"] == f"Not started: {payload['launch_error']}."
    prepared = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan")
    assert prepared["launch_error"] is None and prepared["message"].startswith("Not started.")
    assert _warnings(prepared) == [f"Warning: {payload['launch_error']}."]
    assert path.read_text(encoding="utf-8") == content


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize("phase", ["create-plan", "implement-task"])
def test_a_launch_that_started_late_is_found_by_the_next_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, phase: str
) -> None:
    """The launch passed its time limit and its session started all the same: "Try again" finds it, whether the record
    holds nothing or the session of another phase. A plain launch says nothing of the other open sessions, and names a
    stopped one that no record holds, unless its name says another phase."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent=f"sph-{phase}")
    if phase == "implement-task":
        record = sessions.empty()
        sessions.add_session(record, phase="create-plan", id="0000aaaa", session_id=None, title="SMP_5 sph-plan s n")
        sessions.save(_record_under_tmp / "SMP_5.json", record)
    others = [
        _listed("mine", work_dir, id="0000bbbb", sessionId="0000bbbb-x"),
        _listed("SMP_5 sph-diag open", work_dir, id="0000eeee", sessionId="0000eeee-x"),
        _waiting("stopped", work_dir, id="0000cccc", sessionId="0000cccc-x"),
        _waiting("SMP_5 sph-diag s n", work_dir, id="0000dddd", sessionId="0000dddd-x"),
    ]
    fake = _Claude(monkeypatch, agents=others, bg=subprocess.TimeoutExpired(cmd="claude", timeout=60))
    # Nothing is said of the other sessions, so none of their conversations, hours of work each, is read.
    monkeypatch.setattr(claude_launcher, "last_turn", lambda session: pytest.fail("a conversation was read"))

    def launch() -> dict:
        return claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd=phase, short_name="s n", launch=True)

    first = launch()
    assert first["launch_error"] == "timed out after 60 s" and len(fake.bg_calls()) == 1
    title = f"SMP_5 {'sph-plan' if phase == 'create-plan' else 'sph-implem'} s n"
    fake.agents = [*others, _listed(title, work_dir)]
    again = launch()
    assert len(fake.bg_calls()) == 1 and again["launch_error"] is None
    assert again["message"].startswith(f'"{title}" is already running (session d689aff2)')
    [stopped] = _warnings(first)
    assert '"stopped" (session 0000cccc)' in stopped


@pytest.mark.usefixtures("in_sample")
def test_a_plain_launch_starts_with_a_warning_when_the_sessions_cannot_be_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Refused, the first launch of a phase would never go on a machine where the listing fails."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    fake = _Claude(monkeypatch, agents="not a list")
    payload = claude_launcher.build_payload(str(_fake_worktree(tmp_path)), 5, "T", next_cmd="create-plan", launch=True)
    assert len(fake.bg_calls()) == 1 and payload["launch_error"] is None
    [warning] = _warnings(payload)
    assert "the running sessions could not be read" in warning


@pytest.mark.parametrize("printed", ["backgrounded · d689aff2 · x\n", "backgrounded · d689aff2 · x\n".encode()])
def test_a_launch_cut_after_it_printed_its_id_is_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, printed: str | bytes
) -> None:
    """The session runs: a command that is cut does not cut it. What a cut command printed comes as bytes."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _Claude(monkeypatch, bg=subprocess.TimeoutExpired(cmd="claude", timeout=60, output=printed))
    payload = claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True)
    assert payload["launch_error"] is None
    assert payload["message"].startswith('Started "SMP_6 sph-plan t" (session d689aff2).')
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["d689aff2"]


@pytest.mark.usefixtures("in_sample")
@pytest.mark.parametrize(
    ("fields", "said", "named"),
    [
        ({"state": "done"}, None, False),
        ({"state": "blocked"}, "[phase: report] create-plan · #5\n\nNext phase: implement-task.", False),
        ({"state": "blocked"}, "[phase: question] create-plan · #5\n1. Which one?", True),
        ({"state": "blocked"}, None, True),
        ({"state": "working"}, None, True),
        ({}, None, True),
    ],
    ids=["done", "blocked on its report", "blocked on a question", "blocked", "working", "no state"],
)
def test_a_led_launch_does_not_name_a_finished_phase(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    conversations,
    fields: dict,
    said: str | None,
    named: bool,
) -> None:
    """The plan that has just reported commits nothing more. Claude Code may list it as blocked, reading in its report
    that the next phase waits for a go: the report itself tells that it is over."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path, agent="sph-implement-task")
    record = sessions.empty()
    sessions.add_session(record, phase="create-plan", id="0000aaaa", session_id=None, title="SMP_5 sph-plan s n")
    sessions.save(_record_under_tmp / "SMP_5.json", record)
    if said is not None:
        content = [{"type": "text", "text": said}]
        message = {"role": "assistant", "stop_reason": "end_turn", "content": content}
        conversations("plan-full", {"type": "assistant", "message": message})
    plan = _listed("SMP_5 sph-plan s n", work_dir, id="0000aaaa", sessionId="plan-full", **fields)
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch), plan])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="implement-task", launch=True, led=True)
    assert len(fake.bg_calls()) == 1
    assert [("0000aaaa" in line) for line in _warnings(payload)] == ([True] if named else [])


# --------------------------------------------------------------------------- #
# The reviewer runs: the key's command denied, the quota read
# --------------------------------------------------------------------------- #

KEY_COMMAND = "print-a-key --entry 'an entry'"
KEY_RULES = [f"Bash({KEY_COMMAND})", f"Bash({KEY_COMMAND}:*)"]


def _pin(worktree: Path, agent: str = "sph-create-plan") -> dict:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    agents = worktree / ".claude" / "agents"
    agents.mkdir(parents=True, exist_ok=True)
    (agents / f"{agent}.md").write_text("# stub agent body\n", encoding="utf-8")
    return claude_launcher.build_payload(str(worktree), 311, "Title", next_cmd=agent.removeprefix("sph-"))


def test_pin_write_denies_the_key_command(
    sample: Sample, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In the worktree and in the main checkout, once; every other key and rule kept, and no pin in the main one."""
    monkeypatch.chdir(sample.main)
    write_settings(sample.main, {"reviewer_api_key_helper": KEY_COMMAND}, "settings.local.json")
    (sample_worktree / ".claude").mkdir(exist_ok=True)
    mine = {"allow": ["Bash(git status)"], "deny": ["Read(secret)"]}
    (sample_worktree / SETTINGS_REL).write_text(json.dumps({"permissions": mine, "model": "x"}), encoding="utf-8")
    for _ in range(2):
        assert _pin(sample_worktree)["phase_agent_pinned"] is True
        assert _settings(sample_worktree) == {
            "permissions": {"allow": ["Bash(git status)"], "deny": ["Read(secret)", *KEY_RULES]},
            "model": "x",
            "agent": "sph-create-plan",
            "effortLevel": "high",
        }
        assert _settings(sample.main) == {"permissions": {"deny": KEY_RULES}}


def test_pin_write_without_the_key_command_changes_no_permission(
    sample: Sample, sample_worktree: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The setting gone, the rules that were there stay: none added, none removed."""
    monkeypatch.chdir(sample.main)
    (sample_worktree / ".claude").mkdir(exist_ok=True)
    (sample_worktree / SETTINGS_REL).write_text(json.dumps({"permissions": {"deny": KEY_RULES}}), encoding="utf-8")
    assert _pin(sample_worktree)["phase_agent_pinned"] is True
    assert _settings(sample_worktree)["permissions"] == {"deny": KEY_RULES}
    assert not (sample.main / SETTINGS_REL).exists()


@pytest.mark.parametrize("content", ['{"trial_projects": [],}', {"reviewer_api_key_helper": ""}])
def test_a_refused_key_command_warns_and_the_pin_is_written(
    sample: Sample,
    sample_worktree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    content: str | dict,
) -> None:
    monkeypatch.chdir(sample.main)
    path = write_settings(sample.main, content, "settings.local.json")
    assert _pin(sample_worktree)["phase_agent_pinned"] is True
    assert str(path) in capsys.readouterr().err
    assert _settings(sample_worktree) == {"agent": "sph-create-plan", "effortLevel": "high"}
    assert not (sample.main / SETTINGS_REL).exists()


@pytest.mark.parametrize("content", ["{not json", '{"permissions": []}', '{"permissions": {"deny": "x"}}'])
def test_a_main_checkout_file_that_cannot_hold_the_rules_is_left_as_it_is(
    sample: Sample,
    sample_worktree: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    content: str,
) -> None:
    monkeypatch.chdir(sample.main)
    write_settings(sample.main, {"reviewer_api_key_helper": KEY_COMMAND}, "settings.local.json")
    (sample.main / ".claude").mkdir(exist_ok=True)
    (sample.main / SETTINGS_REL).write_text(content, encoding="utf-8")
    assert _pin(sample_worktree)["phase_agent_pinned"] is True
    assert (sample.main / SETTINGS_REL).read_text(encoding="utf-8") == content
    assert "warning: " in capsys.readouterr().err
    assert _settings(sample_worktree)["permissions"] == {"deny": KEY_RULES}


USAGE = """\
You are using your subscription.

Current session: 42% used · 2h 10m of 5h · resets Dec 18 at 10pm (Europe/Paris)
Current week (all models): 31.5% used · day 2 of 7 · resets Dec 24 at 1pm (Europe/Paris)
Current week (one model): 90% used · resets Dec 24 at 1pm (Europe/Paris)
"""
LIMITS = {
    "status": "allowed",
    "unifiedWindows": {
        "five_hour": {"utilization": 0.77, "resetsAt": 1797630000, "status": "allowed"},
        "seven_day": {"utilization": 0.24, "resetsAt": 1797944400, "status": "allowed"},
    },
}


def _without(path: list[str], value: object = None) -> dict:
    """:data:`LIMITS` with the field at ``path`` replaced by ``value``."""
    info: dict = json.loads(json.dumps(LIMITS))
    where = info
    for name in path[:-1]:
        where = where[name]
    where[path[-1]] = value
    return info


def test_quota_sources_are_read() -> None:
    """The two lines of ``/usage``, the two windows of a ``rate_limit_event``; anything else is no measure, never an
    error."""
    from datetime import UTC, datetime, timedelta

    from launchers import claude as launcher  # type: ignore[import-not-found]

    assert launcher.read_usage(USAGE) == (42.0, 31.5, 2)
    for text in (
        "",
        USAGE.replace("Current session", "Session"),
        USAGE.replace("(all models)", "(every model)"),
        USAGE.replace("day 2 of 7", "day two"),
        USAGE.replace("day 2 of 7", "day 9 of 7"),
        USAGE.replace("42%", "much"),
    ):
        assert launcher.read_usage(text) is None, text
    line = "Current session: 42% used · {}resets at 10pm (Europe/Paris)"
    for given, minutes in (("3h 25m of 5h · ", 205), ("1h of 5h · ", 60), ("25m of 5h · ", 25), ("", None)):
        assert launcher.session_elapsed(line.format(given)) == (minutes and timedelta(minutes=minutes)), given

    def read(info: object) -> object:
        return launcher.read_event(json.dumps({"type": "rate_limit_event", "rate_limit_info": info}))

    event = read(LIMITS)
    assert (event.reading.five_hour.used, event.reading.seven_day.used) == (77.0, 24.0)
    assert event.reading.five_hour.resets_at == datetime(2026, 12, 18, 21, 40, tzinfo=UTC)
    assert event.limit_reached is False
    assert read({**LIMITS, "status": "rejected"}).limit_reached is True
    for info in (
        None,
        [],
        {},
        _without(["unifiedWindows"]),
        _without(["unifiedWindows", "five_hour"]),
        _without(["unifiedWindows", "seven_day"], "24%"),
        _without(["unifiedWindows", "seven_day", "utilization"], "0.24"),
        _without(["unifiedWindows", "seven_day", "utilization"], True),
        _without(["unifiedWindows", "five_hour", "resetsAt"], "soon"),
        _without(["unifiedWindows", "five_hour", "resetsAt"], 1e30),
    ):
        assert read(info).reading is None, info
    for line in ("", "not json", "[]", "3", '{"type": 7}'):
        assert launcher.read_event(line) == launcher.RunEvent(), line


def test_a_sub_agents_answer_is_not_the_agents() -> None:
    """A sub-agent's answer comes in the run's stream with the tool call that started it: the agent's last words
    are its own."""
    from launchers import claude as launcher  # type: ignore[import-not-found]

    def said(**more: object) -> str | None:
        answer = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}, **more}
        return launcher.read_event(json.dumps(answer)).text

    assert said() == "Done."
    assert said(parent_tool_use_id=None) == "Done."
    assert said(parent_tool_use_id="toolu_1") is None


# --------------------------------------------------------------------------- #
# The resume of a phase whose session has stopped
# --------------------------------------------------------------------------- #

_TITLE = "SMP_6 sph-plan s n"
_ENDED = {
    "type": "assistant",
    "message": {"role": "assistant", "stop_reason": "end_turn", "content": [{"type": "text", "text": "done"}]},
}  # noqa: E501
_ASKED = {
    "type": "assistant",
    "message": {
        "role": "assistant",
        "stop_reason": "tool_use",
        "content": [{"type": "tool_use", "name": "AskUserQuestion", "input": {}}],
    },
}  # noqa: E501
_WORKING = {
    "type": "assistant",
    "message": {
        "role": "assistant",
        "stop_reason": "tool_use",
        "content": [{"type": "tool_use", "name": "Bash", "input": {}}],
    },
}  # noqa: E501
_TOLD = {"type": "user", "message": {"role": "user", "content": "go on"}}
# A message of another session, as Claude Code writes it: one of its own.
_DELIVERED = {"type": "user", "isMeta": True, "message": {"role": "user", "content": "Another Claude session sent…"}}
# Lines that are no message of the conversation.
_NOISE = [
    {"type": "system", "subtype": "turn_duration"},
    {"type": "api-request-blob", "message": {"role": "assistant", "content": []}},
    {"type": "assistant", "isSidechain": True, "message": {"role": "assistant", "content": []}},
    {"type": "last-prompt"},
]


@pytest.fixture
def conversations(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch):
    """Write the conversation that Claude Code keeps for a session: its events, one JSON line each (a string as it
    is)."""
    home = tmp_path_factory.mktemp("claude-home")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(home))

    def write(session: str, *events: object) -> Path:
        path = home / "projects" / "-a-worktree" / f"{session}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        lines = [event if isinstance(event, str) else json.dumps(event) for event in events]
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    return write


def _stopped_record(records: Path, *, full: str | None = _FULL_ID, phase: str = "create-plan", **more: list) -> None:
    """A record whose plan session ``gone0000`` has stopped; ``more`` adds lists to it (``earlier_sessions``…)."""
    from launchers import sessions  # type: ignore[import-not-found]

    record = sessions.empty()
    record["short_name"] = "s n"
    sessions.add_session(record, phase=phase, id="gone0000", session_id=full, title=_TITLE)
    record.update(more)
    sessions.save(records / "SMP_6.json", record)


def _job(sid: str = "gone0000", **fields: object) -> dict:
    """A stopped job, as ``claude agents --json --all`` lists it."""
    return {"id": sid, "sessionId": _FULL_ID, "kind": "background", "name": _TITLE, "status": "stopped", **fields}


def _launch(tmp_path: Path, **given: object) -> dict:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    return claude_launcher.build_payload(str(tmp_path), 6, "T", next_cmd="create-plan", launch=True, **given)


def test_a_stopped_session_whose_job_is_listed_is_woken_with_no_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Its job keeps its agent, its name and Remote Control: any other flag would start a copy of it. One entry is
    kept, with the id that the resume printed; the message says it was resumed, with its conversation."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _TOLD, _ENDED, *_NOISE)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()])
    payload = _launch(tmp_path)
    [(argv, kwargs)] = fake.bg_calls()
    assert argv == ["claude", "--bg", "--resume", _FULL_ID, claude_launcher.RESUMED_LINE]
    assert kwargs["cwd"] == str(tmp_path)
    assert _record(_record_under_tmp, 6)["sessions"] == [
        {"phase": "create-plan", "id": "gone0000", "session_id": _FULL_ID, "title": _TITLE}
    ]
    assert payload["launch_error"] is None
    assert payload["message"] == (
        f'Resumed "{_TITLE}" (session gone0000), with its whole conversation. '
        "It is in the desktop app's sidebar and on the phone.\n"
        "In a terminal: claude attach gone0000"
    )


@pytest.mark.parametrize("state", ["blocked", "working"])
@pytest.mark.parametrize("full", [_FULL_ID, None], ids=["", "its full id not recorded"])
def test_a_session_still_listed_with_no_process_is_woken(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    conversations,
    state: str,
    full: str | None,
) -> None:
    """Claude Code stops the process of a session left idle for hours and still lists it: without a ``pid``, it does
    not run. With one, it does, and nothing starts. The full id that the record lacks, the listing having failed at the
    first launch, is the listing's."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp, full=full)
    conversations(_FULL_ID, _TOLD, _ENDED)
    job = _waiting(_TITLE, tmp_path, id="gone0000", state=state)
    fake = _Claude(monkeypatch, agents=[job])
    payload = _launch(tmp_path)
    assert [argv for argv, _kwargs in fake.bg_calls()] == [
        ["claude", "--bg", "--resume", _FULL_ID, claude_launcher.RESUMED_LINE]
    ]
    assert payload["launch_error"] is None
    assert payload["message"].startswith(f'Resumed "{_TITLE}" (session gone0000)')
    assert _record(_record_under_tmp, 6)["sessions"][0]["session_id"] == _FULL_ID
    fake.agents = [{**job, "pid": 4242}]
    payload = _launch(tmp_path)
    assert len(fake.bg_calls()) == 1
    assert payload["message"].startswith(f'"{_TITLE}" is already running (session gone0000)')


@pytest.mark.parametrize("removed", [True, False], ids=["removed", "not removed"])
def test_a_copy_started_in_place_of_a_wake_is_removed_and_never_recorded(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, removed: bool
) -> None:
    """Claude Code, which holds the session (its process has just died, and it restarts it), starts a copy in place of
    waking it and prints the copy's id: it is no session of the phase. Nothing is resumed, the copy goes, and a second
    launch is asked for."""
    _stopped_record(_record_under_tmp)
    before = _record(_record_under_tmp, 6)
    conversations(_FULL_ID, _ENDED)
    copied = conversations("c0c0c0c0-full", _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()], bg=_proc(0, stdout="backgrounded · c0c0c0c0 · x\n"))
    fake.on_bg = lambda: fake.agents.append(_listed(_TITLE, tmp_path, id="c0c0c0c0", sessionId="c0c0c0c0-full"))
    if not removed:
        fake.rm = _proc(1, stderr="permission denied\n")
    payload = _launch(tmp_path)
    assert ["claude", "rm", "c0c0c0c0"] in [argv for argv, _kwargs in fake.calls]
    assert _record(_record_under_tmp, 6) == before
    assert json.loads(mark_file(copied).read_text(encoding="utf-8"))["archived"] is True
    assert payload["launch_error"]
    assert payload["message"] == f"Not started: {payload['launch_error']}."
    assert "--resume" not in payload["message"]
    assert ("claude rm c0c0c0c0" in payload["message"]) is not removed
    assert "archived" not in payload["message"]


@pytest.mark.parametrize("recorded_job", [False, True], ids=["the recorded job removed", "still listed"])
def test_a_stopped_job_that_holds_the_phases_conversation_under_another_id_is_woken(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, recorded_job: bool
) -> None:
    """A resume that timed out but started all the same, or one done by hand, is a job that the record does not hold:
    it is the phase as it stands, never doubled, and the record takes its id."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations("cleared-0000", _ENDED)
    other = _waiting(_TITLE, tmp_path, id="bbbb0000", sessionId="cleared-0000")
    fake = _Claude(monkeypatch, agents=[other], stopped=[_job()] if recorded_job else [])
    payload = _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == ["claude", "--bg", "--resume", "cleared-0000", claude_launcher.RESUMED_LINE]
    assert payload["message"].startswith(f'Resumed "{_TITLE}" (session bbbb0000)')
    [entry] = _record(_record_under_tmp, 6)["sessions"]
    assert (entry["id"], entry["session_id"]) == ("bbbb0000", "cleared-0000")
    # The recorded job, still listed, would continue the same conversation beside the phase.
    assert _changes(fake) == ["--bg", *(["rm gone0000"] if recorded_job else [])]
    warnings = _warnings(payload)
    assert len(warnings) == (1 if recorded_job else 0)
    assert all("gone0000" in line and "removed" in line for line in warnings)


def _changes(fake: _Claude) -> list[str]:
    """What the launch changed in Claude Code, in order: ``--bg`` for a session, ``rm <id>``."""
    return [" ".join(argv[1:]) if argv[1] == "rm" else argv[1] for argv, _kw in fake.calls if argv[1] in ("--bg", "rm")]


def _warnings(payload: dict) -> list[str]:
    return [line for line in payload["message"].splitlines() if line.startswith("Warning: ")]


@pytest.mark.parametrize("case", ["the removal fails", "it has a process", "the resume fails"])
def test_the_old_recorded_job_that_stays_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, case: str
) -> None:
    """The phase is resumed all the same, and the message says not to open the old job, with its removal. One that has a
    process may be at work: never removed. A resume that failed removes nothing: neither would be left."""
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations("cleared-0000", _ENDED)
    other = _waiting(_TITLE, tmp_path, id="bbbb0000", sessionId="cleared-0000")
    old = _job(pid=4242) if case == "it has a process" else _job()
    fake = _Claude(monkeypatch, agents=[other], stopped=[old])
    if case == "the removal fails":
        fake.rm = _proc(1, stderr="permission denied\n")
    elif case == "the resume fails":
        fake.bg = _proc(1, stderr="boom\n")
    payload = _launch(tmp_path)
    if case == "the resume fails":
        assert payload["launch_error"] == "boom"
        assert _changes(fake) == ["--bg"] and _warnings(payload) == []
        return
    assert payload["launch_error"] is None and payload["message"].startswith("Resumed ")
    assert _changes(fake) == ["--bg", *(["rm gone0000"] if case == "the removal fails" else [])]
    [warning] = _warnings(payload)
    assert "claude rm gone0000" in warning and "do not open it" in warning


@pytest.mark.parametrize("removed", [True, False], ids=["removed", "not removed"])
def test_an_old_job_made_by_hand_from_the_conversation_before_the_clear_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, removed: bool
) -> None:
    """Such a job takes the recorded id again, without the phase's name: its conversation does not go on in the phase, and
    the message gives it, for the work that it may hold."""
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations(_FULL_ID, _ENDED)
    conversations("cleared-0000", _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job("bbbb0000", sessionId="cleared-0000"), _job(name=None)])
    if not removed:
        fake.rm = _proc(1, stderr="permission denied\n")
    payload = _launch(tmp_path)
    assert _changes(fake) == ["--bg", "rm gone0000"]
    assert payload["message"].startswith(f'Resumed "{_TITLE}" (session bbbb0000)')
    [warning] = _warnings(payload)
    assert "gone0000" in warning and f"claude --resume {_FULL_ID}" in warning
    assert ("claude rm gone0000" in warning) is not removed
    assert "conversation goes on" not in warning and "same conversation" not in warning and "None" not in warning


@pytest.mark.parametrize("name", ["number-hold-red-blue", None], ids=["another name", "no name"])
@pytest.mark.parametrize("case", ["the recorded id", "the recorded id, cleared", "another id"])
def test_a_job_without_the_phases_name_is_put_back_as_the_phases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    conversations,
    case: str,
    name: str | None,
) -> None:
    """Made by hand from the conversation alone, a job has neither the phase's name nor its model: woken, the phase would
    go on under both. It is removed, its conversation resumed as the phase's, and the message says the name it had. Under
    the recorded id, after a ``/clear``, it may be one made by hand from the conversation before it, with work of its own:
    the message gives that conversation too."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    sessions.write_leader(_record_under_tmp, "gone0000", "someone", "claude-x")
    held = _FULL_ID if case == "the recorded id" else "cleared-0000"
    if held != _FULL_ID:
        assert sessions.write_cleared_session(_record_under_tmp, "gone0000", held)
    conversations(_FULL_ID, _ENDED)
    conversations(held, _ENDED)
    short = "bbbb0000" if case == "another id" else "gone0000"
    jobs = [_job(short, name=name, sessionId=held if case == "another id" else _FULL_ID)]
    if case == "another id":
        jobs.append(_job())
    fake = _Claude(monkeypatch, agents=[], stopped=jobs)
    payload = _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == claude_launcher.session_argv(
        "sph-create-plan", _TITLE, claude_launcher.RESUMED_LINE, model="claude-x", resume=held
    )
    assert _changes(fake) == [f"rm {short}", "--bg", *(["rm gone0000"] if case == "another id" else [])]
    assert payload["launch_error"] is None
    assert payload["message"].startswith(f'Resumed "{_TITLE}" (session d689aff2)')
    put_back, *others = _warnings(payload)
    assert short in put_back and "claude-x" in put_back and (name or "no name") in put_back
    assert ("A /clear made in it is not followed" in put_back) is (case == "another id")
    assert (f"claude --resume {_FULL_ID}" in put_back) is (case == "the recorded id, cleared")
    assert len(others) == (1 if case == "another id" else 0)
    [entry] = _record(_record_under_tmp, 6)["sessions"]
    assert (entry["id"], entry["session_id"]) == ("d689aff2", held)
    # Under its new id too, the phase keeps its model for a later resume, and its leader.
    assert sessions.leaders(_record_under_tmp)["d689aff2"] == {"leader": "someone", "model": "claude-x"}


@pytest.mark.parametrize("case", ["the removal fails", "it has a process"])
def test_a_job_without_the_phases_name_that_stays_is_not_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, case: str
) -> None:
    """A flag on a job still listed starts a copy of it. One that Claude Code has just started again may be at work: its
    removal would cut its turn."""
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    running = {"pid": 4242} if case == "it has a process" else {}
    fake = _Claude(monkeypatch, agents=[], stopped=[_job(name="number-hold-red-blue", **running)])
    fake.rm = _proc(1, stderr="permission denied\n")
    payload = _launch(tmp_path)
    assert _changes(fake) == ([] if running else ["rm gone0000"])
    assert payload["launch_error"] and payload["message"].startswith("Not started: ")
    assert "number-hold-red-blue" in payload["message"] and "claude rm gone0000" in payload["message"]
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["gone0000"]


def test_a_resume_that_fails_once_the_job_is_removed_loses_no_conversation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """The record lacked the conversation, which the listing alone gave: written before the job goes, a later launch
    resumes it. The line by hand is the one with the flags."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp, full=None)
    conversations(_FULL_ID, _ENDED)
    job = _waiting("number-hold-red-blue", tmp_path, id="gone0000")
    fake = _Claude(monkeypatch, agents=[job], bg=_proc(1, stderr="boom\n"))
    payload = _launch(tmp_path)
    assert payload["launch_error"] == "boom"
    assert _changes(fake) == ["rm gone0000", "--bg"]
    argv = claude_launcher.session_argv("sph-create-plan", _TITLE, claude_launcher.RESUMED_LINE, resume=_FULL_ID)
    assert f"\n  {claude_launcher.manual_command(str(tmp_path), argv)}" in payload["message"]
    [warning] = _warnings(payload)
    assert "gone0000" in warning and "removed" in warning and "conversation" in warning
    assert _record(_record_under_tmp, 6)["sessions"][0]["session_id"] == _FULL_ID
    fake.agents, fake.bg = [], None
    assert _launch(tmp_path)["message"].startswith(f'Resumed "{_TITLE}" (session d689aff2)')
    assert fake.bg_calls()[-1][0] == argv


@pytest.mark.parametrize("why", ["not listed", "no conversation"])
def test_a_copy_whose_conversation_is_not_found_is_said(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, why: str
) -> None:
    """It may stay in the desktop app as a second entry of the phase: never taken for marked."""
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()], bg=_proc(0, stdout="backgrounded · c0c0c0c0 · x\n"))
    if why == "no conversation":
        fake.on_bg = lambda: fake.agents.append(_listed(_TITLE, tmp_path, id="c0c0c0c0", sessionId="c0c0c0c0-full"))
    payload = _launch(tmp_path)
    assert ["claude", "rm", "c0c0c0c0"] in [argv for argv, _kwargs in fake.calls]
    assert "could not be marked archived" in payload["launch_error"]


@pytest.mark.usefixtures("in_sample")
def test_a_session_whose_job_was_removed_is_resumed_as_a_take_over_is(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Only its conversation is left: its agent, its title as name and Remote Control, and the model of its first
    launch, are given again. Led, the first message names the one who leads, and the leader is recorded again."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    _stopped_record(_record_under_tmp)
    sessions.write_leader(_record_under_tmp, "gone0000", LEADER, "claude-x")
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[_leader(monkeypatch)])
    payload = claude_launcher.build_payload(str(work_dir), 6, "T", next_cmd="create-plan", launch=True, led=True)
    message = f"[orchestrator] session {LEADER}\n\n{claude_launcher.RESUMED_LINE}"
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == claude_launcher.session_argv("sph-create-plan", _TITLE, message, model="claude-x", resume=_FULL_ID)
    assert payload["launch_error"] is None and payload["message"].startswith(f'Resumed "{_TITLE}" (session d689aff2)')
    assert sessions.leaders(_record_under_tmp)["d689aff2"] == {"leader": LEADER, "model": "claude-x"}


@pytest.mark.parametrize(
    ("events", "cut"),
    [
        ([_TOLD, _ENDED], False),
        ([_TOLD, _ASKED, *_NOISE], False),
        ([_TOLD, _WORKING], True),
        ([_ENDED, _TOLD], True),
        ([_ENDED, _TOLD, *_NOISE], True),
        (["not json", "{also not"], True),
        ([_ENDED, _DELIVERED, *_NOISE], True),
    ],
    ids=[
        "ended",
        "waits on a question",
        "in a tool call",
        "told and cut",
        "told, then noise",
        "cannot be read",
        "a message of another session, unanswered",
    ],
)
def test_the_cut_line_follows_when_the_turn_did_not_end(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    conversations,
    events: list,
    cut: bool,
) -> None:
    """A turn ended on the assistant's ``end_turn``, or on a question that waits for its answer; anything else, a
    conversation that cannot be read included, adds the cut line."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, *events)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()])
    _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    lines = [claude_launcher.RESUMED_LINE, *([claude_launcher.TURN_CUT_LINE] if cut else [])]
    assert argv[-1] == "\n\n".join(lines)


_FORM = "✅ Pushed.\n\n[phase: question] create-plan · #6\n1. Which one?"


_TEXT = {"type": "text", "text": _FORM}


def _hears(text: str) -> dict:
    return {"type": "user", "message": {"role": "user", "content": text}}


_BACK = "[phase: given back] create-plan · #6"
_CHAT = [_hears("Why?"), says("m-8", {"type": "text", "text": "Because."})]
_ANSWER = "[orchestrator]\n\nSettled: 1 A."
_READ = {"type": "tool_result", "tool_use_id": "t-2", "content": [{"type": "text", "text": _ANSWER}]}


@pytest.mark.parametrize(
    ("events", "waits"),
    [
        ([says("m-1", _TEXT)], True),
        ([says("m-1", _TEXT), *_CHAT], True),
        ([says("m-1", _TEXT), *_CHAT, _WORKING], True),
        ([says("m-1", _TEXT), {"type": "user", "message": {"role": "user", "content": [_READ]}}], True),
        ([_hears(_ANSWER), _ASKED], True),
        ([_hears(_ANSWER), says("m-1", _TEXT)], True),
        ([says("m-1", _TEXT), *_CHAT, _hears(_ANSWER)], False),
        ([says("m-1", _TEXT), _hears(_ANSWER), *_CHAT], False),
        ([says("m-1", _TEXT), {"type": "attachment", "attachment": {"type": "queued_command", "prompt": _ANSWER}}],
         False),
        ([says("m-1", _TEXT, stop="tool_use"), *_CHAT], False),
        (_CHAT, False),
        ([], False),
        ([says("m-1", _TEXT), *_CHAT, *sent(_BACK, **ARRIVED), _WORKING], False),
        ([says("m-1", _TEXT), says("m-7", {"type": "text", "text": _BACK})], False),
        ([says("m-1", _TEXT), *sent("[phase: user leads] create-plan · #6 · this phase", **ARRIVED), _WORKING], False),
        ([says("m-1", _TEXT), *sent(f"{_BACK}\n\n{_FORM}", **ARRIVED), _WORKING], True),
        ([*sent(_BACK, **ARRIVED), says("m-1", _TEXT)], True),
        ([says("m-1", _TEXT), *sent(_BACK, part={"is_error": True}), *_CHAT], True),
    ],
    ids=["asked", "then a chat", "in a chat", "read in a file", "a card", "answered, then asked", "answered",
         "answered, then a chat", "answered in a turn", "said in its work", "a chat alone", "nothing",
         "given back by a message", "given back", "taken over", "given back with its question", "then asked",
         "a message that did not arrive"],
)  # fmt: skip
def test_a_phase_waits_until_it_is_answered(conversations, events: list[dict], waits: bool) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversations(_FULL_ID, *events)
    assert claude_launcher.waits(_FULL_ID, lambda text: text.startswith("[orchestrator]")) is waits


def test_the_last_turn_says_what_the_agent_ended_it_on(conversations) -> None:
    """The text of the last message alone, with the message's own id and time: what Claude Code writes later, or the
    same words said again, never look the same."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    thought = says("m-2", {"type": "thinking", "thinking": ""}, at="2026-12-25T10:00:01Z")
    late = {"type": "pr-link", "timestamp": "2026-12-25T11:00:00Z"}
    conversations(_FULL_ID, _TOLD, thought, says("m-2", _TEXT, at="2026-12-25T10:00:02Z"), *_NOISE, late)
    turn = claude_launcher.last_turn(_FULL_ID)
    assert (turn.ended, turn.asked, turn.text) == (True, False, _FORM)
    assert (turn.mark, turn.at) == ("m-2", "2026-12-25T10:00:02Z")
    conversations(_FULL_ID, _TOLD, says("m-2", _TEXT), _TOLD, says("m-3", _TEXT))
    assert claude_launcher.last_turn(_FULL_ID).mark == "m-3"
    # The text of an earlier message is not what the turn ended on.
    conversations(_FULL_ID, _TOLD, says("m-2", _TEXT, stop="tool_use"), says("m-3", {"type": "thinking"}))
    assert claude_launcher.last_turn(_FULL_ID).text is None
    conversations(_FULL_ID, _TOLD, _ASKED)
    assert claude_launcher.last_turn(_FULL_ID).asked is True
    conversations(_FULL_ID, says("m-2", _TEXT), _TOLD, _WORKING)
    turn = claude_launcher.last_turn(_FULL_ID)
    assert (turn.ended, turn.text) == (False, None)
    assert claude_launcher.last_turn("no-conversation") is None


_SUMMARY = [{"type": "system", "subtype": "compact_boundary"}, _hears("This session continues from a summary.")]


@pytest.mark.parametrize(
    ("events", "size"),
    [
        ([requested("m-1", 1, 2, 100), _TOLD, requested("m-2", 2, 30, 400), requested("m-2", 2, 30, 400)], 432),
        ([requested("m-1", 2, 30, 400), requested("m-9", 5, 5, 5, isSidechain=True)], 432),
        ([requested("m-1", 2, 30, 400), requested("m-2", 0, 0, 0), _ENDED, *_NOISE, "cut in the mid"], 432),
        ([requested("m-1", 2, 30, 400), *_SUMMARY, requested("m-2", 1, 60, 0)], 61),
        ([_TOLD, _ENDED], None),
    ],
    ids=["the last request, once", "a sub-agent's", "answers with no count", "after a summary", "no count at all"],
)
def test_the_size_of_a_conversation(conversations, events: list, size: int | None) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversations(_FULL_ID, *events)
    assert claude_launcher.context_size(_FULL_ID) == size


def test_a_conversation_that_is_not_kept_has_no_size(conversations) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    assert claude_launcher.context_size("no-conversation") is None


_CARD = says("m-1", {"type": "tool_use", "id": "t-9", "name": "AskUserQuestion", "input": {}}, stop="tool_use")
_REFUSED = {
    "type": "user",
    "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t-9", "is_error": True}]},
}


@pytest.mark.parametrize(
    ("before", "delivered"),
    [
        (sent(_FORM, **ARRIVED), True),
        (sent(_FORM, part={"is_error": True}), False),
        (sent(_FORM, toolUseResult={"success": False, "message": "No agent of this name"}), False),
        (sent(_FORM)[:1], False),
        (sent("I start.", **ARRIVED), False),
        (sent("[phase: report] create-plan · #6", **ARRIVED), False),
        ([*sent(_FORM, **ARRIVED), says("m-1", _TEXT), _TOLD], False),
        ([*sent(_FORM, **ARRIVED), _CARD, _TOLD], True),
        (sent(f"{_BACK}\n\n{_FORM}", **ARRIVED), True),
        ([], False),
    ],
    ids=["arrived", "refused", "nobody of that name", "no answer", "a plain message", "another kind",
         "in the turn before", "before a card", "with a give-back", "none"],
)  # fmt: skip
def test_the_last_turn_says_whether_its_message_was_delivered(conversations, before: list, delivered: bool) -> None:
    """A tool that found nobody answers with no error, and says so in its result."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversations(_FULL_ID, _TOLD, *before, says("m-9", _TEXT))
    assert claude_launcher.last_turn(_FULL_ID).delivered is delivered


def test_a_give_back_sent_alone_says_nothing_of_the_question_that_follows(conversations) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    both = {"type": "text", "text": f"{_FORM}\n\n{_BACK}"}
    conversations(_FULL_ID, _TOLD, *sent(_BACK, **ARRIVED), says("m-9", both))
    assert claude_launcher.last_turn(_FULL_ID).delivered is False


_REPORT = {"type": "text", "text": "[phase: report] create-plan · #6\nDone."}


@pytest.mark.parametrize(
    ("events", "after", "marks"),
    [
        ([says("m-1", _TEXT), _TOLD, says("m-2", _REPORT)], "", ["m-1", "m-2"]),
        ([says("m-1", _TEXT), _hears(_ANSWER), _WORKING], "", ["m-1"]),
        ([says("m-1", _TEXT), _TOLD, says("m-2", _REPORT)], "m-1", ["m-2"]),
        ([says("m-1", _TEXT), *_CHAT], "m-1", []),
        ([says("m-1", _TEXT), *_CHAT, _WORKING], "", ["m-1"]),
        ([says("m-1", _TEXT), _hears(_ANSWER), says("m-2", _TEXT)], "another", ["m-2"]),
        ([says("m-0", _TEXT), _TOLD, says("m-1", _TEXT), _hears(_ANSWER), _WORKING], "m-0", ["m-1"]),
        ([says("m-0", _TEXT), _TOLD, *sent(_FORM, **ARRIVED), says("m-1", _TEXT), _hears(_ANSWER)], "m-0", []),
        ([says("m-0", _TEXT), _TOLD, *sent(_FORM, **ARRIVED), says("m-1", _TEXT), _TOLD], "m-0", ["m-1"]),
        ([says("m-1", _TEXT, stop="tool_use"), _CARD], "", ["m-1"]),
        ([says("m-0", _TEXT), says("m-1", _TEXT, stop="tool_use"), _CARD, _TOLD, says("m-2", _TEXT)], "m-1", ["m-2"]),
        ([says("m-1", _TEXT, stop="tool_use"), _CARD, _REFUSED, says("m-2", _TEXT)], "", ["m-2"]),
        ([_hears(_ANSWER), *sent(_FORM, **ARRIVED), says("m-1", _TEXT, stop="tool_use"), _CARD, _TOLD], "", ["m-1"]),
        ([says("m-1", {"type": "text", "text": _BACK})], "", []),
        ([says("m-1", _TEXT, stop="tool_use"), _TOLD], "", []),
        ([], "", []),
        ([], "m-1", []),
    ],
    ids=["two since the start", "written over at the start", "after a mark", "a chat since", "in a turn",
         "a mark of another conversation", "written over", "delivered, then answered", "delivered", "on a card",
         "after a card", "on a refused card", "sent, then on a card", "a give-back",
         "said in its work", "nothing", "nothing since a mark"],
)  # fmt: skip
def test_the_messages_since_a_mark(conversations, events: list[dict], after: str, marks: list[str]) -> None:
    """The oldest first: each one that asked or reported at the end of a turn, and was not handled by hand."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversations(_FULL_ID, *events)
    found = claude_launcher.messages(_FULL_ID, after, lambda text: text.startswith("[orchestrator]"))
    assert [turn.mark for turn in found] == marks
    assert all(turn.ended and turn.text and turn.at for turn in found)


@pytest.mark.parametrize(
    ("events", "mark"),
    [
        ([says("m-1", _TEXT), _hears(_ANSWER), _WORKING, _TOLD, says("m-2", _TEXT)], "m-1"),
        ([says("m-1", _TEXT), _hears(_ANSWER), says("m-2", _TEXT), _hears(_ANSWER)], "m-2"),
        ([_hears(_ANSWER), says("m-1", _TEXT)], ""),
        ([says("m-1", _TEXT)], ""),
        ([], ""),
    ],
    ids=["asked since", "answered", "started", "never written to", "nothing"],
)
def test_the_mark_from_which_a_conversation_is_followed(conversations, events: list[dict], mark: str) -> None:
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversations(_FULL_ID, *events)
    assert claude_launcher.starting_mark(_FULL_ID, lambda text: text.startswith("[orchestrator]")) == mark


def test_a_failed_resume_gives_the_resume_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Never a new session's: by hand, the conversation is resumed too. The record is left as it was."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    _Claude(monkeypatch, agents=[], stopped=[_job()], bg=_proc(1, stderr="no such conversation\n"))
    payload = _launch(tmp_path)
    assert payload["launch_error"] == "no such conversation"
    argv = ["claude", "--bg", "--resume", _FULL_ID, claude_launcher.RESUMED_LINE]
    assert payload["message"].endswith(f"\n  {claude_launcher.manual_command(str(tmp_path), argv)}")
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["gone0000"]


def test_the_conversation_of_a_clear_is_resumed_each_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """A ``/clear`` gave the session a new conversation, which the guard recorded: it is resumed, and written in the
    entry, so a second resume, under the new short id, finds it again."""
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations("cleared-0000", _ENDED)
    fake = _Claude(monkeypatch, agents=[])
    _launch(tmp_path)
    assert _record(_record_under_tmp, 6)["sessions"][0]["session_id"] == "cleared-0000"
    fake.bg = _proc(0, stdout="backgrounded · e5e5e5e5 · x\n")
    _launch(tmp_path)
    resumed = [argv[argv.index("--resume") + 1] for argv, _kwargs in fake.bg_calls()]
    assert resumed == ["cleared-0000", "cleared-0000"]
    assert [(e["id"], e["session_id"]) for e in _record(_record_under_tmp, 6)["sessions"]] == [
        ("e5e5e5e5", "cleared-0000")
    ]


def test_a_conversation_that_is_not_kept_starts_the_phase_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    _stopped_record(_record_under_tmp)
    conversations("another-one", _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()])
    payload = _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    assert "--resume" not in argv
    assert payload["message"].endswith(
        f'\nWarning: "{_TITLE}" (session gone0000) was not resumed: Claude Code no longer keeps its conversation.'
    )


def _working_run() -> dict:
    from launchers import sessions  # type: ignore[import-not-found]

    pid = os.getpid()
    return {"phase": "create-plan", "session_id": "run-1", "pid": pid, "started": sessions.process_started(pid),
            "model": None, "permission_mode": "auto", "taken_over": None}  # fmt: skip


@pytest.mark.parametrize("named", [None, "gone0000"], ids=["the launch's own", "named"])
@pytest.mark.parametrize(
    "case",
    ["unreadable", "open again", "a run works", "a set-aside run works", "beside", "beside, unknown", "no --all"],
)
def test_a_resume_that_would_run_beside_another_starts_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    _record_under_tmp: Path,
    conversations,
    case: str,
    named: str | None,
) -> None:
    """Two sessions never run in one worktree: nothing starts, ``launch_error`` says why, and the message says that
    nothing started; for the launch's own resume and for one that names the session alike."""
    more: dict = {}
    agents: object = []
    stopped: object = [_job()]
    if case == "unreadable":
        agents = "not a list"
    elif case == "open again":  # in the app, under another short id
        agents = [_listed("opened", tmp_path.parent, id="ffff0000", sessionId=_FULL_ID)]
    elif case == "a run works":
        more["runs"] = [_working_run()]
    elif case == "a set-aside run works":
        more["earlier_runs"] = [_working_run()]
    elif case == "beside":
        agents = [_listed("SMP_6 sph-plan by hand", tmp_path, id=None, sessionId="other")]
    elif case == "beside, unknown":
        agents = [_listed("a name of the user", tmp_path, id=None, sessionId="other")]
    else:
        stopped = "not a list"
    _stopped_record(_record_under_tmp, **more)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=agents, stopped=stopped)
    payload = _launch(tmp_path, resume=named)
    assert fake.bg_calls() == []
    assert payload["launch_error"]
    assert payload["message"] == f"Not started: {payload['launch_error']}."
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["gone0000"]


def test_a_resume_beside_a_session_of_another_phase_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """A session that is known to be of another phase does not work on this one."""
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(
        monkeypatch, agents=[_listed("SMP_6 sph-diag x", tmp_path, id=None, sessionId="o")], stopped=[_job()]
    )
    _launch(tmp_path)
    assert len(fake.bg_calls()) == 1


@pytest.mark.parametrize("given", [{}, {"fresh": True}], ids=["resume", "fresh"])
def test_no_launch_beside_a_set_aside_session_that_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, given: dict
) -> None:
    """An earlier setup's session that the sweep could not remove still runs in the worktree: no launch, new or
    resumed, starts beside it, and the message gives the command that removes it."""
    earlier = {"phase": "implement-task", "id": "oldd0000", "session_id": "old-full", "title": "SMP_6 sph-implem o"}
    _stopped_record(_record_under_tmp, earlier_sessions=[earlier])
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[_listed("SMP_6 sph-implem o", tmp_path, id="oldd0000", sessionId="x")])
    payload = _launch(tmp_path, **given)
    assert fake.bg_calls() == []
    assert "claude rm oldd0000" in payload["launch_error"]
    assert payload["message"] == f"Not started: {payload['launch_error']}."


def test_fresh_starts_a_new_session_beside_one_that_could_be_resumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()])
    payload = _launch(tmp_path, fresh=True)
    [(argv, _kwargs)] = fake.bg_calls()
    assert "--resume" not in argv and payload["message"].startswith('Started "')
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["gone0000", "d689aff2"]


@pytest.mark.parametrize(
    "case", ["removed", "its conversation from the list", "no conversation", "the removal fails", "no list", "no start"]
)
def test_fresh_removes_the_stopped_session_it_replaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, case: str
) -> None:
    """Two entries of one name in the app, and opening the old one would put two sessions in the worktree. Its
    conversation is kept, in the record too, and the message says how to come back to it; when there is none to come
    back to, or when it could not be removed, the message says how to."""
    _stopped_record(
        _record_under_tmp, full=None if case in ("its conversation from the list", "no conversation") else _FULL_ID
    )
    conversations(_FULL_ID, _ENDED)
    job = _job(sessionId=None) if case == "no conversation" else _job()
    fake = _Claude(monkeypatch, agents=[], stopped="not a list" if case == "no list" else [job])
    if case == "the removal fails":
        fake.rm = _proc(1, stderr="permission denied\n")
    elif case == "no start":
        fake.bg = _proc(1, stderr="boom\n")
    payload = _launch(tmp_path, fresh=True)
    record = _record(_record_under_tmp, 6)["sessions"]
    if case == "no start":
        assert _changes(fake) == ["--bg"] and _warnings(payload) == []
        return
    removed = case in ("removed", "its conversation from the list")
    assert _changes(fake) == ["--bg", *(["rm gone0000"] if removed or case == "the removal fails" else [])]
    assert [entry["id"] for entry in record] == ["gone0000", "d689aff2"]
    assert record[0]["session_id"] == (None if case == "no conversation" else _FULL_ID)
    [warning] = _warnings(payload)
    assert ("--launch --resume gone0000" in warning) is removed
    assert ("claude rm gone0000" in warning) is not removed


def test_fresh_removes_every_stopped_job_of_the_conversation_it_replaces(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """The recorded one, and one that a resume done by hand left under another id: the record does not hold that id, and
    its removal is given with the job's own."""
    _stopped_record(_record_under_tmp)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job("bbbb0000"), _job(), _job("cccc0000", sessionId="another")])
    payload = _launch(tmp_path, fresh=True)
    assert _changes(fake) == ["--bg", "rm bbbb0000", "rm gone0000"]
    by_hand, recorded = _warnings(payload)
    assert "(session bbbb0000)" in by_hand and "(session gone0000)" in recorded
    assert "--resume gone0000" in by_hand and "--resume gone0000" in recorded


def test_fresh_starts_nothing_while_a_session_of_the_phase_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    _stopped_record(_record_under_tmp)
    fake = _Claude(monkeypatch, agents=[_listed(_TITLE, tmp_path, id="gone0000")])
    payload = _launch(tmp_path, fresh=True)
    assert fake.bg_calls() == [] and "is already running (session gone0000)" in payload["message"]


def test_a_set_aside_session_named_is_resumed_and_brought_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Named by either of its ids. Its resume refuses nothing for its being set aside; once it started, it is the
    task's current session again."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    earlier = {"phase": "create-plan", "id": "oldd0000", "session_id": "old-full", "title": "SMP_6 sph-plan old"}
    _stopped_record(_record_under_tmp, earlier_sessions=[earlier])
    conversations("old-full", _ENDED)
    fake = _Claude(monkeypatch, agents=[])
    payload = _launch(tmp_path, resume="old-full")
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == claude_launcher.session_argv(
        "sph-create-plan", "SMP_6 sph-plan old", claude_launcher.RESUMED_LINE, resume="old-full"
    )
    assert payload["message"].startswith('Resumed "SMP_6 sph-plan old" (session d689aff2)')
    saved = _record(_record_under_tmp, 6)
    assert [entry["id"] for entry in saved["sessions"]] == ["gone0000", "d689aff2"]
    assert saved["earlier_sessions"] == []


def test_a_failed_resume_of_a_set_aside_session_leaves_it_set_aside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    earlier = {"phase": "create-plan", "id": "oldd0000", "session_id": "old-full", "title": "SMP_6 sph-plan old"}
    _stopped_record(_record_under_tmp, earlier_sessions=[earlier])
    conversations("old-full", _ENDED)
    _Claude(monkeypatch, agents=[], bg=_proc(1, stderr="boom\n"))
    payload = _launch(tmp_path, resume="oldd0000")
    assert payload["launch_error"] == "boom"
    saved = _record(_record_under_tmp, 6)
    assert [entry["id"] for entry in saved["earlier_sessions"]] == ["oldd0000"]


@pytest.mark.parametrize(
    ("named", "error"),
    [
        ("nothing0", "the task's record holds no session nothing0"),
        ("impl0000", "the session impl0000 is of another phase than create-plan"),
        ("gone0000", 'Claude Code no longer keeps the conversation of "SMP_6 sph-plan s n" (session gone0000)'),
    ],
)
def test_a_resume_named_that_cannot_be_done_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, named: str, error: str
) -> None:
    """Under the record's lock: one that changed after ``next_step.py`` checked it. No new session in its place."""
    from launchers import sessions  # type: ignore[import-not-found]

    impl = {"phase": "implement-task", "id": "impl0000", "session_id": "i-full", "title": "SMP_6 sph-implem s n"}
    _stopped_record(_record_under_tmp, earlier_sessions=[impl])
    fake = _Claude(monkeypatch, agents=[])
    payload = _launch(tmp_path, resume=named)
    assert fake.bg_calls() == []
    assert payload["launch_error"] == error
    assert sessions.load(_record_under_tmp / "SMP_6.json")["sessions"][0]["id"] == "gone0000"


@pytest.mark.parametrize("recorded", [None, "claude-x"])
def test_a_resume_with_no_job_runs_on_the_model_of_its_first_launch_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, recorded: str | None
) -> None:
    """The model recorded at its first launch, else none, its agent's: a --model given now does not stand in."""
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    if recorded is not None:
        sessions.write_leader(_record_under_tmp, "gone0000", "someone", recorded)
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[])
    _launch(tmp_path, model="claude-given")
    [(argv, _kwargs)] = fake.bg_calls()
    assert (argv[argv.index("--model") + 1] if "--model" in argv else None) == recorded


def test_an_older_session_resumed_by_name_becomes_the_phases_latest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """A --fresh started a newer one; the user went back to the older one: once resumed, it is the one a later launch
    resumes."""
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    record = sessions.load(_record_under_tmp / "SMP_6.json")
    sessions.add_session(record, phase="create-plan", id="newr0000", session_id="newer", title=_TITLE)
    sessions.save(_record_under_tmp / "SMP_6.json", record)
    conversations(_FULL_ID, _ENDED)
    _Claude(monkeypatch, agents=[])
    _launch(tmp_path, resume="gone0000")
    assert [entry["id"] for entry in _record(_record_under_tmp, 6)["sessions"]] == ["newr0000", "d689aff2"]


def test_a_cleared_session_whose_job_is_listed_is_woken_by_the_jobs_own_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """A stopped job is woken by the session id it was started with, which ``claude agents --json --all`` gives it: it
    then continues the conversation of its last ``/clear``. Woken by that conversation's id, Claude Code would start
    another job, with no name. The entry keeps the conversation of the ``/clear``."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    _stopped_record(_record_under_tmp)
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations("cleared-0000", _ENDED)
    fake = _Claude(monkeypatch, agents=[], stopped=[_job()])
    _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == ["claude", "--bg", "--resume", _FULL_ID, claude_launcher.RESUMED_LINE]
    assert _record(_record_under_tmp, 6)["sessions"][0]["session_id"] == "cleared-0000"


def test_a_set_aside_session_opened_by_hand_is_named_by_its_own_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """Opened by hand, it has no short id: the way out is to close it, never a claude rm of a job that is gone."""
    earlier = {"phase": "create-plan", "id": "oldd0000", "session_id": "old-full", "title": "SMP_6 sph-plan old"}
    _stopped_record(_record_under_tmp, earlier_sessions=[earlier])
    fake = _Claude(monkeypatch, agents=[_listed("by hand", tmp_path, id=None, sessionId="old-full")])
    payload = _launch(tmp_path)
    assert fake.bg_calls() == []
    assert "close it (session old-full, opened by hand)" in payload["launch_error"]
    assert "claude rm" not in payload["launch_error"]


def test_a_set_aside_session_that_runs_the_launch_is_told_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    """Never told to remove itself: it starts no phase, and the user decides."""
    earlier = {"phase": "create-plan", "id": "oldd0000", "session_id": "old-full", "title": "SMP_6 sph-plan old"}
    _stopped_record(_record_under_tmp, earlier_sessions=[earlier])
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "old-full")
    fake = _Claude(monkeypatch, agents=[_listed("SMP_6 sph-plan old", tmp_path, id="oldd0000", sessionId="old-full")])
    payload = _launch(tmp_path)
    assert fake.bg_calls() == []
    assert payload["launch_error"].startswith('this session, "SMP_6 sph-plan old", is one that an earlier setup')
    assert "claude rm" not in payload["launch_error"]


@pytest.mark.usefixtures("in_sample")
def test_without_launch_an_open_set_aside_session_is_not_the_phase_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path
) -> None:
    """An earlier setup's session open in the worktree is named as such, never as the task's current one."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]
    from launchers import sessions  # type: ignore[import-not-found]

    work_dir = _fake_worktree(tmp_path)
    record = sessions.empty()
    record["earlier_sessions"] = [
        {"phase": "create-plan", "id": "oldd0000", "session_id": "old-full", "title": "SMP_5 sph-plan old"}
    ]
    sessions.save(_record_under_tmp / "SMP_5.json", record)
    _Claude(monkeypatch, agents=[_listed("SMP_5 sph-plan old", work_dir, id="oldd0000", sessionId="old-full")])
    payload = claude_launcher.build_payload(str(work_dir), 5, "T", next_cmd="create-plan", short_name="s n")
    assert "already running" not in payload["message"]
    assert (
        'Warning: "SMP_5 sph-plan old", a session that an earlier setup of the task left, set aside, is open in this '
        "worktree (session oldd0000): it is not the task's current one."
    ) in payload["message"]


def test_a_taken_over_session_with_no_job_is_resumed_in_its_runs_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations
) -> None:
    """A take-over made the session from a run, in that run's permission mode: its job removed, it comes back in that
    mode, not in the user's default one, where it would stop on a prompt that nobody sees."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    run = {"phase": "create-plan", "session_id": _FULL_ID, "pid": None, "started": None, "model": None,
           "permission_mode": "acceptEdits", "taken_over": _FULL_ID}  # fmt: skip
    _stopped_record(_record_under_tmp, runs=[run])
    conversations(_FULL_ID, _ENDED)
    fake = _Claude(monkeypatch, agents=[])
    _launch(tmp_path)
    [(argv, _kwargs)] = fake.bg_calls()
    assert argv == claude_launcher.session_argv(
        "sph-create-plan", _TITLE, claude_launcher.RESUMED_LINE, resume=_FULL_ID, permission_mode="acceptEdits"
    )


@pytest.mark.parametrize("how", ["set aside", "resumed once with its job"])
def test_a_taken_over_session_keeps_its_runs_mode_after_a_clear(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _record_under_tmp: Path, conversations, how: str
) -> None:
    """Its recorded conversation becomes the one of its /clear, set aside or resumed: the run that a take-over made it
    from follows, and its resume with no job is still in that run's mode."""
    from launchers import sessions  # type: ignore[import-not-found]

    run = {"phase": "create-plan", "session_id": _FULL_ID, "pid": None, "started": None, "model": None,
           "permission_mode": "acceptEdits", "taken_over": _FULL_ID}  # fmt: skip
    _stopped_record(_record_under_tmp, runs=[run])
    assert sessions.write_cleared_session(_record_under_tmp, "gone0000", "cleared-0000")
    conversations("cleared-0000", _ENDED)
    path = _record_under_tmp / "SMP_6.json"
    if how == "set aside":
        sessions.set_aside_recorded(path, _record_under_tmp, ["gone0000"])
        given: dict = {"resume": "gone0000"}
    else:
        _Claude(monkeypatch, agents=[], stopped=[_job()])
        _launch(tmp_path)
        given = {}
    fake = _Claude(monkeypatch, agents=[])
    fake.bg = _proc(0, stdout="backgrounded · gone0000 · x\n")
    _launch(tmp_path, **given)
    argv = fake.bg_calls()[-1][0]
    assert argv[argv.index("--resume") + 1] == "cleared-0000"
    assert argv[argv.index("--permission-mode") + 1] == "acceptEdits"


# --------------------------------------------------------------------------- #
# The archive mark of a conversation
# --------------------------------------------------------------------------- #

_UNARCHIVED = {"archived": False, "at": "2026-12-22T13:14:48.219Z", "by": "cli"}  # as a resume leaves it


@pytest.mark.parametrize("mark", [None, _UNARCHIVED])
def test_a_conversation_is_marked_as_the_desktop_app_does(tmp_path: Path, mark: dict | None) -> None:
    """The three keys that the app writes; the conversation itself is left as it is."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversation = write_conversation(tmp_path, _FULL_ID, mark)
    before = conversation.read_bytes()
    assert claude_launcher.archive_conversation(conversation) is None
    written = json.loads(mark_file(conversation).read_text(encoding="utf-8"))
    assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z", written.pop("at"))
    assert written == {"archived": True, "by": "sdk"}
    assert conversation.read_bytes() == before
    assert [path.name for path in mark_file(conversation).parent.iterdir()] == ["archived.json"]


@pytest.mark.parametrize(
    ("mark", "archived"),
    [
        ('{"archived":true,"at":"2026-12-22T13:13:15.302Z","by":"sdk"}', True),
        ('{"archived": true, "reason": "a key of a later version"}', True),
        ('{"archived": false, "reason": "a key of a later version"}', False),
        ("not json", False),
        ("[]", False),
        ("[" * 1_000_000, False),  # RecursionError in json.loads
    ],
)
def test_a_mark_already_set_or_of_another_shape_is_left_as_it_is(tmp_path: Path, mark: str, archived: bool) -> None:
    """The format is Claude Code's, and not promised: a file that the harness does not know is never written over, and
    the reason names the conversation; one that says archived needs nothing."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversation = write_conversation(tmp_path, _FULL_ID, mark)
    reason = claude_launcher.archive_conversation(conversation)
    assert mark_file(conversation).read_text(encoding="utf-8") == mark
    assert reason is None if archived else _FULL_ID in reason


def test_a_mark_that_cannot_be_written_is_a_reason(tmp_path: Path) -> None:
    """Never an exception: no finish, sweep or session fails on it."""
    from launchers import claude as claude_launcher  # type: ignore[import-not-found]

    conversation = write_conversation(tmp_path, _FULL_ID)
    conversation.with_suffix("").write_text("a file where the directory goes", encoding="utf-8")
    assert _FULL_ID in claude_launcher.archive_conversation(conversation)
