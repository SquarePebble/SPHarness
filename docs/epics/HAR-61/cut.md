# The cut, as audited

Audit by `sph-plan-slice-auditor`. Nothing critical. Changes after it:

- #63 uses the same test file as #62 (the hold covers both files).
- #64: the name is `argv[1]`, the test runs the script by subprocess.
- #63: an empty name behaves as `hello()` does; the orchestrator passes on the answer of #62.
- #63's issue says to merge the base first when its implementation starts (the page `lead-epic.md` does not say it).

Noted: each task runs the whole `scripts/tests/` suite at its gate. By the "one task is enough" test, this is one task cut in three on purpose.
