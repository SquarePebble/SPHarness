"""A run of GitHub Actions as ``gh run list`` gives it, and a clock that only the sleeps move: for the tests of the
scripts that wait for CI. Import them only as ``from SPHarness.tests._ci_runs import <names>``."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Clock:
    t: float = 0.0
    sleeps: list[float] = field(default_factory=list)
    on_sleep: list[Callable[[], None]] = field(default_factory=list)

    def now(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.t += seconds
        if self.on_sleep:
            self.on_sleep.pop(0)()


def ci_run(
    name: str,
    status: str = "completed",
    *,
    conclusion: str = "success",
    number: int = 1,
    workflow: int = 1,
    event: str = "push",
    workflow_name: str | None = None,
) -> dict[str, Any]:
    """``name`` is the title that the workflow gives to its runs (``run-name:``), or else its own name."""
    return {
        "name": name,
        "workflowName": name if workflow_name is None else workflow_name,
        "status": status,
        "conclusion": conclusion if status == "completed" else "",
        "databaseId": number,
        "workflowDatabaseId": workflow,
        "event": event,
        "url": f"https://ci/runs/{number}",
    }
