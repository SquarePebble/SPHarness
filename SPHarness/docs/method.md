# The development method

This page opens the method by which a task goes from its issue to its
merged pull request, through the phases of the pipeline.

**What to read.** The prompt of a phase names what it reads. In any other
session, read [SPHarness/docs/rules.md](rules.md) (the method's rules), then
the project's `docs/project/rules.md` and `docs/project/context.md`, before
doing substantive work; the method's rules list the docs to read on demand.

**No auto-memory.** Do not use or write Claude Code auto-memory for this
project: `AGENTS.md`, `docs/` and `SPHarness/docs/` are the only durable
context.

**How work starts.** A task starts with `/sph-setup-task …`, in a session on
the main checkout; its phases then follow one another, driven by buttons. An
idea too large for one task is an epic: `/sph-epic`, there too. Every command,
and how to start a phase by hand: [overview.md](overview.md), "Commands".

**The quality gate.** Its three runs are in
[SPHarness/docs/rules.md](rules.md), "The quality gate".
