# Bug × product lane — what differs from the default flow

This lane follows [phase-protocols.md](../phase-protocols.md) except for
what is stated here. Fixing a bug is not building a feature: the flow is
diagnose-first.

`setup → diagnose → fix (implement + review loop) → finish`

Its two phases are in the table of [overview.md](../overview.md), "The phases of
each lane": the diagnosis replaces the plan. The review loop of the fix runs a
bug roster.

---

## `diagnose-task` (`sph-diagnose-task`)

**Runs on**: the worktree.
**Input**: the issue (from the task facts).
**Writes**: the diagnosis story, `docs/stories/<prefix>-<N>.story.md`, and its
review record, through `plan_review.py`, when a review or the alignment check ran; on the user's yes, an Iceberg issue
(`kind:feature,target:product`, a sub-issue carrying
`Supersedes #<N>`) and follow-up issues.
**Output**: root cause, fix plan (the files it expects to touch, its
blast radius), red-test spec, or a `Fallback accepted: <reason>` line
when no unit test can reproduce the bug.
**Next phase**: `implement-task` (a fix: finalizing starts the implem
session), chosen at FINALIZE. When the bug is superseded by the Iceberg issue, or
is no defect, there is no next phase: the diagnosis abandons the task, as
`/sph-abandon-task` does, whose question says what is lost
([phase-protocols.md](../phase-protocols.md), "Abandoning a task"). A bug never becomes an epic
([rules.md](../rules.md), "Issues from a task").

The diagnose prompt holds the whole protocol; it does not read this
file. Its review is one round of `sph-diag-root-cause-skeptic` and
`sph-diag-fix-minimalist`; `sph-plan-delta-auditor` alone checks the
correction, and joins a round the user asks for after it. The
fix-minimalist answers for the project's principles
([adversarial-review.md](../adversarial-review.md) "The principles").

---

## `implement-task` in this lane

Fixes the diagnosed bug in the product's paths
(the setting `paths`, [settings.md](../settings.md)), with the red-test protocol:

1. Write each specified regression test first. Run each one red, one test
   for each command: it must fail for the diagnosed reason, not on an import
   or collection error. Record in the story's `Progress notes`, for each
   test, before the next run, which replaces the log:
   - the command `python SPHarness/scripts/verify.py --quick <file>::<test>`;
   - the line of the test runner's summary that names the failure
     (`FAILED …` or `ERROR …` with pytest), as printed;
   - only when that line is cut or does not say why the test failed, the
     lines of `.sph/verify/quick.log` that do.
2. Apply the minimal fix; run the tests green.
3. Fix at the diagnosed scope: no drive-by refactor or cleanup. Work
   wider than the cause is an `Iceberg:` discovery, never part of the bug
   PR; other work found on the way is a discovery
   ([issue-links.md](../issue-links.md)). A change to the planned file
   list is a line of the `Progress notes`, with its reason.
4. With an accepted `Fallback accepted:` line, implement the plan and
   record the alternative evidence in the story's `Progress notes`.
5. Run the impacted gate, open the PR, run the review loop.

### Review loop in this lane

The loop is the shared one ([adversarial-review.md](../adversarial-review.md)
"The code-review loop"), with the product lanes' rounds and cap; only
the roster differs. `review_ledger.py start-round` reads the lane from
the issue's labels at round 1, records it in the ledger and returns the
roster (`--bug-product` / `--no-bug-product` override it):

- **full round**: `sph-review-edge-case-hunter` (regression is the main
  risk), `sph-review-correctness-hunter` (what the fix breaks elsewhere
  in the repo), `sph-review-fit-auditor` in round 1 only (the project
  rules, duplicates, leftovers, simplification, efficiency, altitude)
  and `sph-review-regression-proof` (the red output the story records,
  root cause against symptom, diff against plan);
- **delta round**: `sph-review-edge-case-hunter` and
  `sph-review-correctness-hunter`
  ([adversarial-review.md](../adversarial-review.md), "Rosters");
- **`check` round**: no reviewer, the finding verifier alone. From round 3
  on, it reads a small fix of ordinary findings, with no conflict solved
  by hand beside it
  ([adversarial-review.md](../adversarial-review.md), "Stop rule").

The fix is at the diagnosed scope, so a pre-existing bug (the
correctness hunter) and an altitude finding (the fit auditor) are asked
as "follow-up" / "skip" only: neither is fixed in the bug's PR. A
breach of a principle is asked as in every lane: "fix" or "keep it: the
principle is knowingly broken here". A finding on the fix's own code — a
duplicate, a simplification, an efficiency finding — is fixed by default,
as in every lane.

`sph-review-acceptance-auditor` does not run:
for a bug, acceptance is the red test, which `sph-review-regression-proof`
audits. It receives `explained`, the files a review fix touched after
round 1 and the review ledger, which count as explained in its
diff-against-plan audit. The finding verifier runs once per round, as in
every lane.
