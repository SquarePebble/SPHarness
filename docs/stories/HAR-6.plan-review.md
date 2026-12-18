# HAR-6 — plan review

## Round 1

split_hash: 66e6861c1dac (reviewed); bdac88899f3a after the round's corrections

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | clarify | "A page fixes its text" makes every message a doc quotes a contract, which would keep most wording tests. | resolved — a message is a contract when a script or an agent parses it, or a page tells its reader to act on it; a quote as example does not count |
| R1-2 | scope-guardian | discuss | Q1: carrying the rule into the projects' agents (implement line) is beyond the issue's "projects' own tests" out-of-scope, and partial (`sph-plan-dev-proxy` still says "the gate demands 100% on changed lines"). | resolved — the user chose "every project" (D9), the dev-proxy line included |
| R1-3 | scope-guardian | discuss | "A line no real use reaches is the user's decision" adds an ask-the-user step the issue does not name. | resolved — part of the user's choice (D9) |
| R1-4 | slice-auditor | improve | Slice 3 is called "pure-logic", but `test_review_ledger.py` builds a git repository per test: slices 3 and 4 overlap on it. | resolved — slice 3 named by its three modules and owns their fixtures; slice 4 excludes them |
| R1-5 | slice-auditor | improve | Slice 6's "Done when" lacks the full-run time and the list of removed groups (the testmon way would replace tests). | resolved — both added |
| R1-6 | slice-auditor | discuss | Slice 1's group-level inventory of every module is most of the PR; it could be module-level, groups classified by each cutting slice. | resolved — kept at the round (the issue asks it, case 1), then superseded by D10 at the alignment check: the inventory is per module |
| R1-7 | slice-auditor | discuss | Slice 6 (selection) could come right after slice 2 instead of last. | resolved — the user chose the chain with the selection last (D1, intake answer "split as proposed"); kept |
| R1-8 | concrete-planner | improve | `sph-plan-dev-proxy.md.j2` ("the gate demands 100% on changed lines"), `phase-protocols.md:157` and the implement commands still carry line coverage or the old first bullet. | resolved — D8 (planner's call) keeps the first bullet, so `phase-protocols.md` and the commands stay true; the dev-proxy line is reconciled (D9, task 5) |
| R1-9 | concrete-planner | improve | The junit total cannot rank setups. | resolved — `--durations=0 --durations-min=0` added (D7) |
| R1-10 | concrete-planner | improve | AC-4's test never reads `coverage.ini`. | resolved — the value is verified by a manual check and CI's measured run |
| R1-11 | concrete-planner | improve | The band comment of `coverage.ini` is not planned. | resolved — in C-2, task 6 and AC-5 |
| R1-12 | concrete-planner | clarify | D7 and the Notes disagree on the junit run (coverage, copy). | resolved — run as the measured run, in a copy with coverage (D7, Notes) |
| R1-13 | concrete-planner | clarify | The CI comment's "About 6 minutes" would be set from a local time. | resolved — left as it is |
| R1-14 | concrete-planner | clarify | AC-3's test is not named. | resolved — AC-3 names its test |
| R1-15 | concrete-planner | clarify | Task 4 is written for one answer of Q1 only. | resolved — with D9 the rule stays in `SPHarness/docs/rules.md` |
| R1-16 | concrete-planner | clarify | The `verify.py` change is not tied to its functions (`FLOOR_BAND`, `_measured`, docstring, help). | rejected — implementation detail |

Questions after the round: Q1 (who the rule governs) — the user chose "every project": the rule in the method's page, the two agent lines reconciled (D9).

## Alignment check

- Slice 1's scope — the user chose "rule, tripwire, timings" (confirmed when restated): the inventory is per module, the classification of groups moves to the cut slices (D10). The extra timing run waits until no other task of this repository runs its checks (D3, D7). The planner's calls D4 to D8 were not reopened.
- Principle 9's reach — "forbids line-only tests": as the plan.
- A message's test — "the refusal only": as the plan.
- After main was brought up to date with HAR-4 (`SPHarness/` shipped, so product here): the user chose to relabel the task and its slices `target:product` (D11); #6 relabelled.

split_hash after the alignment check: af02396acaad

## Round 2

split_hash: af02396acaad (reviewed); c2c43dc7b065 after the round's corrections

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-1 | delta-auditor | clarify | The record's R1-6 row still says "kept" while D10 narrowed the inventory. | resolved — R1-6's state updated in this record |
| R2-2 | delta-auditor | clarify | The proposed rule holds the story annotation "(unchanged, D8)", and "every change is proven by tests" reads against the "what does not" list. | resolved (note) |
| R2-3 | delta-auditor | clarify | AC-3's "no rendered agent says…" is broader than the two templates task 5 edits. | resolved — AC-3 says only the two templates of task 5 carry such wording today (checked by grep) |
| R2-4 | slice-auditor | improve | The briefs of slices 4, 5 (and 6) lost the issue's "no contract and no rule loses its last test". | resolved — written in the briefs, with R2-5's correction (a brief is filed as it stands) |
| R2-5 | slice-auditor | clarify | The briefs of slices 4 and 5 point to "slice 3" for the categories and the tripwire, which a filed brief cannot follow. | resolved — categories and tripwire written in full in each brief |
| R2-6 | slice-auditor | clarify | AC-7 ("`SPHarness/tests/agents/` untouched") forbids the test AC-3 adds. | resolved — AC-7: no existing agent rule test removed or weakened; AC-3's is added |
| R2-7 | scope-guardian | redesign | "a script's or a module's arguments…" makes every internal function a contract, which would keep the unit tests the cuts remove; the issue says "a script's". | resolved — "or a module's" dropped: a script's arguments, output (its files included), exit codes, what it refuses |
| R2-8 | scope-guardian | clarify | AC-2 keeps the round-1 wording "a message that is read or fixed is a contract". | resolved — AC-2 in the Design's terms |
| R2-9 | concrete-planner | improve | The 7 `project_check` modules are skipped in the copy, so the D7 run cannot time them. | resolved (note) |
| R2-10 | concrete-planner | improve | The dev-proxy row of `adversarial-review.md` ("coverage infeasibility") goes stale with task 5. | resolved (note) |
| R2-11 | concrete-planner | improve | The inventory file and `.github/workflows/sph-harness.yml` are outside the product implementer's edit scope. | resolved (note) |
| R2-12 | concrete-planner | clarify | The rule ("never a test written only to cover it") and D9/AC-3 ("no test … without the user's yes") disagree on whether the user may approve a line-only test. | resolved — D9's row and AC-3 written as the user's chosen option says: no test written only to cover it; deleting the line or leaving it untested is the user's decision |
| R2-13 | concrete-planner | clarify | AC-7 against AC-3 (as R2-6). | resolved — with R2-6 |

## Check after round 2

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R2-14 | delta-auditor | improve | R2-7 resolved. AC-2's sentence is long and not re-wrapped. | rejected — layout only, no change of meaning |
| R2-15 | delta-auditor | clarify | Slice 3's list of categories may differ from the lists now written in slices 4 and 5. | rejected — the three lists are word for word the same (checked) |
