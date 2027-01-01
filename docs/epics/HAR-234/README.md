# HAR-234 — The harness is self-contained: its own Python everywhere, the project in its own environment

The documents of the epic [#234](https://github.com/SquarePebble/SPHarness/issues/234).
Its issue holds the goal, the decisions and the tasks in order; this page holds
what led to them.

- `README.md`, this page: the discussion, the measures, what was ruled out and
  why, and what the reviewer of the cut changed. It holds decisions: read it whole.
- `ledger.json`: the ledger, read through `epic_ledger.py`.

## Where it comes from

The user first asked what it would cost to support Python 3.9, so that the harness
runs with the Python that macOS ships. The answer led elsewhere: what is wanted is
a harness that stands on its own, while the scripts of the project are called in
the project's own tools and environment. The user then made it a principle.

## What was measured, on 977de03

- **3.9 itself**: 53 places of syntax newer than 3.9, 48 of them an `except` with
  no parentheses; about fifty uses of a newer standard library; and pytest,
  coverage and mypy, whose pinned versions refuse 3.9.
- **Who runs on what**, each script started with `--help`, `.sph/venv` in place.
  By Python 3.9.6: 2 of 39 pass to the harness's environment, 3 run as they are, 34
  crash. By a Python 3.14 outside the environment: all 39 stay on it.
- **From the project to the harness**: a `yaml.py` on the project's `PYTHONPATH`
  makes `check_doc_drift.py` and `render_agents.py` crash, even started by
  `.sph/venv/bin/python`. With `-E -s`, both start.
- **From the harness to the project**: `bricks.environment` gives back the
  project's `PATH`, `VIRTUAL_ENV` and `PYTHONPATH` as they were.
- **The commands**: about 300 places write `python SPHarness/scripts/…`.

## What was ruled out, and why

- **Support of Python 3.9 or 3.12**: the cost stays for good, in older tools and a
  second CI run, and 3.9 receives no more fixes. 3.12 is not on macOS either.
- **Any Python starts a script, which passes at once to the harness's own**: macOS
  has no `python` command, so nothing would start, and an old Python refuses a file
  in the syntax of 3.14 before its first line runs.
- **A short form such as `SPHarness/sph verify`**: `sync_project.py` knows the
  harness's rights and hooks by `SPHarness/scripts/<name>.<extension>`. And one
  right for the launcher alone would allow the scripts that have none on purpose.
- **Scripts that refuse to run outside the environment**: the sessions at work still
  start the new scripts by a bare `python`. A warning is enough; the user may come
  back to it, since the moves from the older versions no longer count (below).
- **A second environment for this repository's own scripts**: here the project is
  the harness, and the same tools would be kept up to date twice.

## What the reviewer of the cut changed

- The refusal left the cut.
- The moves between versions and the lane check of the CI became named exceptions.
- The launcher must say what it does when the environment is missing, and the hooks
  keep their inline guard.
- The harness's tests record what a child process reads through `PYTHONPATH`: the
  isolation must not silence them.

## The versions before this epic are not handled

The cut first asked that every project move to the new version by
`/sph-update-harness`, with the former rights and commands kept beside the new ones.
On 1 January 2027, at the last check of the plan of #235, the user ruled it out: one
project alone has an older version, and it can move by hand, once. So no move from
those versions, nor back to them, has to work by itself. A move between two versions
that have the launcher still must: it starts the version it moves to from a temporary
directory, with no environment beside it, so a script starts another one directly,
on the interpreter of the project's main checkout, and not through the launcher.

## The order

#235 waits for the principle, so that its plan and its reviews rest on the page.
#236, #237 and #238 wait for #235 alone, and are implemented side by side: the user
asked on 1 January 2027 for the epic to go faster, and what they need is the launcher.
#236 and #237 share `harness_env.py`, `adopt.py` and the pages of the installation: the
second one to merge takes in the first. Their plans started before the merge of #235,
on its story.
The first plan of #233 was stopped and its work dropped, on the user's word, so that
it starts from the epic.
