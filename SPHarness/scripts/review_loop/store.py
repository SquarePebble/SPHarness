"""The ledger file and the files of a review: where they are, read, written. How a command refuses."""

from __future__ import annotations

import json
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn

import task_names  # type: ignore[import-not-found]

from utils import atomic_write  # type: ignore[import-not-found]

VERSION = 1


class LedgerError(Exception):
    """An exit-1/2 condition; ``payload`` is printed as JSON."""

    def __init__(self, code: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.code = code
        self.payload = {"error": message, **extra}


def _fail(message: str, **extra: Any) -> NoReturn:
    raise LedgerError(1, message, **extra)


@dataclass
class _Ctx:
    root: Path
    issue: int
    # The branches the loop never runs on — main, master and the project's setting base_branch.
    protected: frozenset[str]
    # The command's input.
    read: Callable[[], str] = lambda: sys.stdin.read()

    @property
    def rel(self) -> str:
        return task_names.names().ledger_path(self.issue)

    @property
    def path(self) -> Path:
        return self.root / self.rel

    @property
    def excludes(self) -> list[str]:
        return [f":(exclude){self.rel}"]

    @property
    def folder(self) -> Path:
        return review_folder(self.root, self.issue)

    def prompt(self, agent: str) -> Path:
        return prompt_file(self.folder, agent)

    def report(self, agent: str) -> Path:
        return report_file(self.folder, agent)


def review_folder(root: Path, issue: int) -> Path:
    """The folder of the task's review, created. It ignores itself, so the worktree stays clean."""
    folder = root / task_names.names().review_dir(issue)
    folder.mkdir(parents=True, exist_ok=True)
    atomic_write(folder.parent / ".gitignore", "*\n")
    return folder


def prompt_file(folder: Path, agent: str) -> Path:
    """The file of ``agent``'s prompt in the review ``folder``."""
    return _in(folder / "prompts", agent)


def report_file(folder: Path, agent: str) -> Path:
    """The file of ``agent``'s report in the review ``folder``."""
    return _in(folder / "reports", agent)


def _in(folder: Path, agent: str) -> Path:
    folder.mkdir(exist_ok=True)
    return folder / f"{agent}.md"


def load(path: Path) -> dict[str, Any]:
    try:
        text = path.read_text(encoding="utf-8") if path.exists() else None
    except UnicodeDecodeError as exc:
        raise LedgerError(2, "corrupt ledger: not valid UTF-8", path=str(path)) from exc
    return _parsed(text, path)


def _parsed(text: str | None, path: Path) -> dict[str, Any]:
    """The ledger that ``text`` holds, an empty one for ``None``; ``path`` names it in an error."""
    if text is None:
        return {"version": VERSION, "rounds": [], "findings": []}
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise LedgerError(2, "corrupt ledger: invalid JSON", path=str(path)) from exc
    if not isinstance(data, dict) or data.get("version") != VERSION:
        raise LedgerError(2, "corrupt ledger: missing or unsupported version", path=str(path))
    if not isinstance(data.get("rounds"), list) or not isinstance(data.get("findings"), list):
        raise LedgerError(2, "corrupt ledger: rounds/findings must be lists", path=str(path))
    return data


def save(path: Path, data: dict[str, Any]) -> None:
    atomic_write(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def _note(fid_round: int, state: str | None, to: str, note: str) -> dict[str, Any]:
    return {"round": fid_round, "from": state, "to": to, "note": note}
