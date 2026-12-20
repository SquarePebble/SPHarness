# HAR-63 — Trial: say goodbye

Second task of the trial epic HAR-61 (a tiny greeting tool in `scripts/`, on the throwaway
branch `trial-epic`). It adds `goodbye(name)` next to the `hello(name)` that HAR-62 writes.

## Problem

The greeting tool of the epic has `hello(name)` (HAR-62) and no way to say goodbye.

## Goal

`scripts/trial_greet.py` has a function `goodbye(name)`, tested in
`scripts/tests/test_trial_greet.py`, and the gate passes.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | A greeting ends with an exclamation mark: `goodbye("Ada")` is `Goodbye, Ada!` (the epic HAR-61: "every greeting ends with an exclamation mark"). | The epic's shared decision, stated in the issue. | A full stop. |
| D2 | (the user's answer on HAR-62's D3, relayed by the orchestrator: `The user's answer: 1 — A`) `goodbye(name)` is `hello(name)` with `Goodbye` in place of `Hello`: the name is stripped of surrounding whitespace (`goodbye("  Ada  ")` is `Goodbye, Ada!`), and an empty name — `""` or whitespace only — gives `Goodbye!`, as `hello` gives `Hello!`; neither raises. Reviewer findings R1-1 to R1-3. | One rule for both functions; the epic's tasks, and the command-line task after them, must not diverge. | A fallback name (`Goodbye, world!`), or an error. |
| D3 | `goodbye` is a plain function that returns a string and does no input or output (planner's call). | Same shape as `hello`, trivial to test. | Printing from the function. |
| D4 | The tests go in the existing `scripts/tests/test_trial_greet.py`, beside those of `hello` (the issue). | Same test file as HAR-62, on purpose. | A test file of its own. |
| D5 | When the implementation starts, the implementer merges the base first (`origin/trial-epic`): by then `scripts/trial_greet.py` and the test file hold HAR-62's work. `goodbye()` is added to them; neither file is re-created (the issue). | The two plans run at once; the implementation is held until HAR-62 has merged. | Re-creating the files, which would conflict. |

## Contracts

### New

- **C-1 — `scripts/trial_greet.py`: `goodbye(name: str) -> str`**. For a non-empty name (after
  stripping surrounding whitespace), returns `Goodbye, <stripped name>!`, as HAR-62's
  `hello` returns `Hello, <stripped name>!`. For an empty or whitespace-only name it behaves
  as `hello` does: returns `Goodbye!`, never raises (D2).

### Changed

None.

## Design

One function in `scripts/trial_greet.py`, after `hello`, built like `hello`: the same way of
building the sentence, the same handling of an empty name (reuse a helper if HAR-62's code
has one; the implementer reads it after the merge of the base). No other file of the
project changes. No doc changes: the tool is a trial, with no page.

## Acceptance criteria

- **AC-1** — `goodbye("Ada")` returns `Goodbye, Ada!`. Verified by:
  `scripts/tests/test_trial_greet.py::test_goodbye_names_the_person`.
- **AC-2** — Surrounding whitespace is stripped: `goodbye("  Ada  ")` returns
  `Goodbye, Ada!`; the result ends with `!` for any non-empty name, and a trailing full stop of the name is
  kept: `goodbye("Ada.")` returns `Goodbye, Ada.!` (the user's answer, alignment 2). Verified by: the same test, on those calls.
- **AC-3** — `goodbye("")` and `goodbye("   ")` return `Goodbye!`, as `hello("")` and
  `hello("   ")` return `Hello!` (D2). Verified by:
  `scripts/tests/test_trial_greet.py::test_goodbye_empty_name_behaves_as_hello`.
- **AC-4** — `hello`'s existing tests still pass, and the gate passes
  (`bash scripts/project/verify.sh check` and `test-all`). Verified by: both commands.

## Task breakdown

1. Merge `origin/trial-epic` (D5); read `scripts/trial_greet.py` and its test file.
2. Tests first: the two tests of AC-1 to AC-3 in `scripts/tests/test_trial_greet.py`
   (`goodbye("") == "Goodbye!"` and `goodbye("   ") == "Goodbye!"` among them); they fail.
3. Add `goodbye(name)` to `scripts/trial_greet.py`; the tests pass.
4. Run the gate (AC-4).

Files: `scripts/trial_greet.py` (edit), `scripts/tests/test_trial_greet.py` (edit).

## Out of scope

Anything else in the tool (`hello`, the command line of HAR-64), docs, a release.

## Notes for the implementer

- The base moves: `origin/trial-epic` may hold more than HAR-62's merge; merge it, then
  read the code before writing a line.
- If the merged `hello("")` does not return `Hello!`, stop and report it: do not let `goodbye`
  diverge from `hello` silently (D2).
