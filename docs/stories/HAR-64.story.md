# HAR-64: Trial: shout

## Problem

Epic #61 builds a small greeting tool in `scripts/`. `hello(name)` exists in
`scripts/trial_greet.py`, but nothing can be run from the command line: no script prints a greeting.

## Goal

A script, `scripts/trial_shout.py`, which prints the greeting of the name it is given, in capitals,
with its test, merged with the gate passing.

## Decisions

| # | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The script prints `hello(name)` in capitals: `Ada` gives `HELLO, ADA!`. The final `!` stays. | The scope of issue #64. Epic #61 decides for all its tasks that every greeting ends with an exclamation mark; `hello()` already does it, and capitals do not change it. | — |
| D2 | The user's answer (relayed by the orchestrator): run with no name at all, the script refuses: it prints how to call it and exits with code 2. | A forgotten argument is a mistake in the call, and the repository's other scripts treat a wrong call this way. | Printing `HELLO!` with success, as for an empty name: nothing would say that the name was forgotten. |
| D3 | The user's answer (relayed by the orchestrator): a name that is given but empty (`""`, or only whitespace) prints `HELLO!`, with success. | It is what `hello()` returns for it (the user's answer on #62), in capitals. | Refusing it. |
| D4 | (planner's call) The argument is read with `argparse`, one positional `name`. | The other scripts of `scripts/` do so, and it gives the usage message and the exit code 2 of D2 with no code of our own. | Reading `sys.argv[1]` by hand, with a hand-written usage message. |
| D5 | The user's answer (relayed by the orchestrator): run with more than one argument, the script refuses, as with no name: usage message, exit code 2. | A name of two words typed without quotes reaches the script as two arguments; the person is told, and types it again with quotes. | Joining the words (a word typed by mistake is greeted too); greeting the first word only (the rest is dropped with no warning). |

## Contracts

New:

- `python scripts/trial_shout.py <name>`: prints `hello(<name>)` in capitals on one line of the
  standard output, and exits with 0. An empty name (`""`, or only whitespace) prints `HELLO!`.
- Called with no name, or with more than one argument: a usage message on the standard error, nothing on the standard output, exit
  code 2.

Changed: None.

## Design

One script, `scripts/trial_shout.py`, which imports `hello` from `trial_greet`, the module beside
it, as `scripts/release_trial.py` imports `try_harness`. It holds no greeting text of its own.

One test file, `scripts/tests/test_trial_shout.py`, which runs the script by subprocess, as the
issue asks.

## Acceptance criteria

- **AC-1** Run with `Ada`, the script prints exactly `HELLO, ADA!` and a newline, and exits with 0.
  Verified by: `scripts/tests/test_trial_shout.py` (a test of that run).
- **AC-2** Run with an empty name (`""`), it prints `HELLO!` and exits with 0.
  Verified by: `scripts/tests/test_trial_shout.py` (a test of that run).
- **AC-3** Run with no argument, it exits with 2, prints nothing on the standard output, and a usage
  message on the standard error.
  Verified by: `scripts/tests/test_trial_shout.py` (a test of that run).
- **AC-4** Run with two arguments (`Ada Lovelace`, unquoted), it refuses in the same way: exit code 2,
  nothing on the standard output, a usage message on the standard error.
  Verified by: `scripts/tests/test_trial_shout.py` (a test of that run).
- **AC-5** The gate passes with the two files added.
  Verified by: `python SPHarness/scripts/verify.py --commit`.

## Task breakdown

1. Write `scripts/tests/test_trial_shout.py` first (AC-1 to AC-4); it fails.
2. Write `scripts/trial_shout.py`; the tests pass.
3. Run the gate (AC-5).

Files: `scripts/trial_shout.py` (new), `scripts/tests/test_trial_shout.py` (new).

## Out of scope

- Any change to `scripts/trial_greet.py`. It also holds `goodbye()` (#63), which this script does
  not use.
