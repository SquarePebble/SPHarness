# HAR-62: Trial: say hello

## Problem

Epic #61 builds a small greeting tool in `scripts/`. It has no first piece yet: no function that
turns a name into a greeting.

## Goal

A function `hello(name)` in the new file `scripts/trial_greet.py`, with its test in
`scripts/tests/test_trial_greet.py`, merged with the gate passing.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | (orchestrator's answer) The greeting ends with an exclamation mark, never a full stop. | Epic #61 decides it for every task: "every greeting ends with an exclamation mark" (issue #61, `docs/epics/HAR-61`). The issue's question 1 is settled by it. | A full stop (goes against the epic). |
| D2 | (planner's call) For a non-empty name the greeting is `Hello, <name>!`, the name used as given: no trimming. | The minimal shape that carries the name and the exclamation mark. Trimming a non-empty name would be new behaviour that no decision covers, and "say goodbye" would have to copy it. Whether a name is empty is judged after stripping whitespace, because the user's answer (D3) says whitespace only counts as empty. | Stripping every name (new behaviour, no decision behind it). |
| D3 | The user's answer (relayed by the orchestrator): an empty name — an empty string or only whitespace — gives `"Hello!"`, and `hello` never raises. | The issue orders the question; the epic does not answer it. "Trial: say goodbye" follows the same rule (`"Goodbye!"`), and so does the command-line task. | `"Hello, world!"` (invents a name); a `ValueError` (an error path for every caller). |
| D4 | (planner's call) The test loads `scripts/trial_greet.py` by its path (`importlib`), since `scripts/` is not a package and its tests have no `scripts` on the import path. Accepted by the orchestrator. | `scripts/tests/` imports nothing from `scripts/` by package; this needs no `__init__.py` and no change to the gate. | Adding `scripts/__init__.py`, or putting `scripts/` on `sys.path`. |
| D5 | (planner's call) `trial_greet.py` holds `hello` and nothing else. | The tasks "say goodbye" and the command line change the same file next to this one: a file with one small function merges easily. | Anticipating their functions here. |

## Contracts

New:

- `hello(name: str) -> str` in `scripts/trial_greet.py`. For a non-empty name it returns
  `"Hello, <name>!"`, the name as given; the result always ends with `!`.
  For an empty name (empty, or only whitespace) it returns `"Hello!"` and never raises (D3).

Changed: None.

## Design

One module, `scripts/trial_greet.py`: a docstring, `from __future__ import annotations` as the
other scripts do, and the one function. It is typed (the gate runs mypy on `scripts/`) and has no
import beyond the standard library, if it needs any.

One test module, `scripts/tests/test_trial_greet.py`: it loads the module by path (D4) and checks
the contract: the greeting of a name, the final `!`, and the empty-name rule (D3). The tests run with `bash scripts/project/verify.sh test scripts/tests/test_trial_greet.py`.

## Acceptance criteria

- **AC-1** `hello("Ada")` returns `"Hello, Ada!"`.
  Verified by: `scripts/tests/test_trial_greet.py` (a test of that call).
- **AC-2** A non-empty name is used as given: `hello("Ada Lovelace")` returns `"Hello, Ada Lovelace!"`.
  Verified by: `scripts/tests/test_trial_greet.py` (a test of that call).
- **AC-3** The greeting of any non-empty name ends with `!` and not with `.`.
  Verified by: `scripts/tests/test_trial_greet.py` (a test over several names, a name that ends with
  a full stop included: `hello("Ada.")` ends with `!`).
- **AC-4** The empty name (`""` and whitespace only) returns `"Hello!"` (D3).
  Verified by: `scripts/tests/test_trial_greet.py` (a test of `hello("")` and `hello("   ")`).
- **AC-5** The gate passes with the two files added.
  Verified by: `bash scripts/project/verify.sh check`, then `bash scripts/project/verify.sh test-all`.

## Task breakdown

1. Write `scripts/tests/test_trial_greet.py` first (AC-1 to AC-4); it fails.
2. Write `scripts/trial_greet.py` with `hello`; the tests pass.
3. Run the gate (AC-5).

Files: `scripts/trial_greet.py` (new), `scripts/tests/test_trial_greet.py` (new).

## Open questions

None.

## Notes for the implementer

- The task "Trial: say goodbye" changes the same two files and runs next to this one, with no link,
  on purpose. Keep this file to `hello` (D5); the second task's implementation waits for this one.
