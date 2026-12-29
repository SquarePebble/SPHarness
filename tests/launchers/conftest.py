"""Shared fixtures of the launchers' tests. The conftest above puts ``SPHarness/scripts/`` on ``sys.path``."""

from __future__ import annotations

from pathlib import Path

import pytest

from SPHarness.tests._sample import SAMPLE_NAMES


@pytest.fixture(autouse=True)
def _record_under_tmp(
    _add_harness_scripts_to_syspath: None,
    request: pytest.FixtureRequest,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> Path | None:
    """No launcher test reads or writes the repository's own ``.git/sph-sessions/``.

    ``sessions.record_path`` points into a fresh temporary directory, kept
    out of ``tmp_path`` (often the work dir itself). ``test_sessions.py``
    tests the real function, so it is left alone there. Returns the
    directory the records go to.
    """
    if request.module.__name__.endswith("test_sessions"):
        return None
    from launchers import sessions  # type: ignore[import-not-found]

    records = tmp_path_factory.mktemp("sph-sessions")
    monkeypatch.setattr(sessions, "record_path", lambda _work_dir, issue: records / SAMPLE_NAMES.sessions_record(issue))
    return records
