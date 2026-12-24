# HAR-98 — Stopping a review at its last round can record a changed finding wrongly

## Symptom

A product task has 4 review rounds at most. When they are used up and the user then changes a decision on a finding,
the review ledger asks whether to run one more round or to stop. The stop (`cap --decision finish`) records what is
done, what is left for a follow-up, and which breach of a principle is knowingly kept. In three cases it records
something false:

- **Another finding fixed in the same commit** (F-008 of the review of #96): it is offered as a follow-up although it is
  fixed or, for a breach, recorded as "keep it: the principle is knowingly broken here".
- **A change made during the triage, its fix committed before `close-round`** (F-011): the same.
- **Code committed before the change was made** (F-012): a finding that nobody fixed is recorded as done, and no
  follow-up is offered.

Expected: a finding fixed is neither offered nor recorded as a principle broken, and one not fixed is still offered.

## Evidence

The three cases, played on the script as it is, through its own commands (a throwaway test on the fixtures of
`SPHarness/tests/test_review_ledger.py`, round 4 of 4, F-003 and the F-002 of the second row being breaches):

| Case | What was really done | What the stop records |
|---|---|---|
| F-008 | F-001, F-002 and F-003 fixed in one commit | `done: [F-001]`, `kept: [F-003]`, F-002 offered as `unfixed-at-stop` |
| F-011 | F-001 and F-002 fixed | no `done`, `kept: [F-002]`, F-001 offered as `unfixed-at-stop` |
| F-012 | an unrelated commit, then the change, with no fix | `done: [F-001]`, no candidate |

The question that `next-round` asks before the stop is wrong in the same way: it calls the fixed findings "still to fix",
and the unfixed one "changed since then and not checked", so the user decides on a false statement.

## Root cause

Nothing in the ledger says which findings a commit fixed: `_done_at_stop` (`SPHarness/scripts/review_ledger.py`) guesses
it from two signs, the moment when `set` reopened the finding (the note `_REOPENED_LATER`, written by `_reopening`) and
code that differs from the head of the last round, and neither sign says what the commit fixed.

- F-008: the first sign is on the changed finding only, never on the others that the same commit fixes, while
  "Changing a settled finding" of `SPHarness/docs/implement-cases.md` has the agent commit the change "with the fixes
  still to do".
- F-011: a change made in the triage gets the note `_REOPENED`, not `_REOPENED_LATER`, whatever is committed next.
- F-012: the diff starts at the round's head, not at the change.

The same guess is made in two places more. Once the loop is closed, `_left_behind` counts any finding that the user
changed as done (the note `_REOPENED_CLOSED`), with no sign of a fix at all, and never the others fixed with it. In a
factory loop, `_done_at_stop` answers nothing, so a finding fixed at the cap is called "still to fix", and a stop records
it so; `cap --decision fixed` can only say that all of them are fixed.

No better guess closes these cases: a commit says that code changed, not which finding it fixes. Only the agent that made
the fix knows.

## Repro strategy

In `SPHarness/tests/test_review_ledger.py`, on the fixtures that it has (`_empty_rounds(led, 3)`, then round 4), beside
`test_a_change_committed_after_the_last_round_is_done_at_the_stop`.

Tests 1, 2 and 5 end on `close-round --fixed …`, a flag that does not exist yet. Their red is recorded with the plain
`close-round` in its place, and fails on the wrong record of the table above, not on a usage error. That plain form is
the symptom, not the proof: it stays red after the fix, by design, for a finding not named is still offered. The proof
that the flag decides, and not the commit, is F-002 of test 1, never named. Tests 3 and 4 go from red to green on the
same commands.

1. `test_a_stop_records_as_done_what_the_agent_said_it_fixed` (F-008): F-001 skipped by the user, F-002 and F-003 (a
   breach) accepted, the round closed; F-001 turned into a fix, one commit, `close-round --fixed F-001,F-003`. The question
   names F-002 alone as still to fix; the stop keeps no breach, and F-002 is the one candidate. It is red today: F-003 is
   recorded as kept.
2. `test_a_fix_committed_during_the_triage_is_done_at_the_stop` (F-011): F-001 and F-002 (a breach) skipped then turned
   into fixes in the triage, the fix committed, `close-round --fixed F-001,F-002`: nothing is still to fix, no breach is
   kept, no candidate. Red today: F-002 kept, F-001 offered.
3. `test_a_change_that_nobody_fixed_is_left_behind_by_the_stop` (F-012): F-001 accepted with "(a)", the round closed, a
   commit of something else, F-001 changed to "(b)", `close-round`: F-001 is still to fix in the question, and the one
   candidate, `unfixed-at-stop`. Red today: it is in `done`, with no candidate.
4. `test_a_change_on_a_closed_loop_is_done_only_when_named`: a product loop stopped with F-001 and F-002 unfixed; F-001
   changed to "(b)", `close-round`: both are candidates (red today: F-001 is lost). Then one commit fixes both, and
   `close-round --fixed F-001,F-002`: no candidate.
5. `test_a_factory_stop_leaves_only_what_was_not_fixed`: round 2, F-001 a must-fix still present, F-002 a breach skipped,
   then turned into a fix, committed and named: the question calls F-001 alone still to fix, the stop keeps no breach, and
   F-001 is the one candidate. Red today: F-002 kept.

## Fix plan

The agent says what it fixed, and the ledger records it: a finding still accepted is done when it was named, in every lane,
the loop closed or not. Nothing is guessed any more.

**`SPHarness/scripts/review_ledger.py`**

- `close-round` takes `--fixed <F-x,F-y>`: the accepted findings whose fix is committed, of the last round or of an earlier
  one that no review checked. Each one gets `"fixed_round": <the last round>`, before the ledger is committed; the key is absent from a finding never named. The command may be run again, on
  a ledger already committed, to add one that was forgotten. Refused, the ledger unchanged and not committed:
  - an ID that is not an accepted finding: the answer lists the wrong IDs, and those that can be named;
  - code not committed, with a hint of its own: commit the fix, then run the same command again. The hint of
    `_require_clean_tree` sends to `next-round`, where the names would be lost.

  No commit is asked for: a fix may turn out to need no change.
- `set`, when it changes a finding, removes the key: the new decision has its own fix. A repeat of the same decision
  leaves it.
- A name holds until the finding is decided again: a check found it still present, or the user changed it. A stop leaves
  the accepted findings with no such name (`_left_at_stop`, in place of `_done_at_stop`), and reads neither git nor the
  history. Those of an earlier round that no review checked are left too, in every lane. `next-round` and
  `cap --decision finish` follow. The question says "fixed and not checked", in a factory loop too, where the first option,
  when only findings never checked are left, is "keep the fixes unchecked". When nothing is left at all, a factory loop asks
  nothing (D6).
- `_left_behind` leaves out a finding by the same key, in place of `_REOPENED_CLOSED` and of the `done` of `closed`, which
  is no longer written.
- What has no reader left goes: `_REOPENED_LATER`, `_change`, the comparison with the committed ledger in `_reopening`.
  The history still says that a change was made after the loop was closed.
- The docstrings that describe the old rule.

**`SPHarness/docs/implement-cases.md`**, "Changing a settled finding", step 3: `close-round --fixed` with every accepted
finding whose fix is committed, the changed one and the others; without it, they are recorded as not
fixed. One that `next-round` or `followups` still lists although it is fixed was not named: run it again with its ID.

**`SPHarness/docs/adversarial-review.md`**: "Follow-ups and the end of the loop" (what is not left behind: a finding that
`close-round --fixed` named), and "What was settled without asking", which gives the same steps.

**Tests**: the five above, and those of the Acceptance. `test_a_change_committed_after_the_last_round_is_done_at_the_stop`
and `test_a_change_after_the_user_stopped_the_loop_is_no_follow_up` give the flag, for they relied on the guess. In
`SPHarness/tests/docs/test_on_demand_docs.py`, the fragment `` `close-round` `` of "Changing a settled finding" becomes the
step with `--fixed`.

**Blast radius.** The stop of a loop, its question, and the follow-ups offered once it is closed. The rounds, the triage and
`cap --decision fixed` do not change. A finding fixed that the agent forgets to name is offered as a follow-up, or as a
breach to keep, and the question says so before the user answers: the mistake is seen, where a wrong "done" is silent. A
ledger under way, changed before this fix, has no name in it: `close-round --fixed` adds it.

## Iceberg check

Local. The guess is made by `_done_at_stop` and `_left_behind` alone, and both read the names after the fix. The normal loop
does not guess: a fix is checked by the next round, or, in a factory loop, declared by `cap --decision fixed`.

## Acceptance

- **AC-1** Each finding that the agent named as fixed, the changed one or another, is neither offered as a follow-up nor
  recorded as a principle knowingly broken; one not named is still offered. Verified by test 1.
- **AC-2** The same for a change made in the triage and fixed before `close-round`. Verified by test 2.
- **AC-3** Code committed since the last round, before or after the change, never makes a finding done by itself. Verified
  by test 3, and `test_a_skip_corrected_before_the_stop_is_left_behind_by_it`, which stays.
- **AC-4** The same rule holds once the loop is closed, and in a factory loop. Verified by tests 4 and 5.
- **AC-5** Each refusal of `close-round --fixed` leaves the ledger as it was; the one for code not committed says to run
  the same command again. Verified by:
  `SPHarness/tests/test_review_ledger.py::test_close_round_refuses_a_fix_it_cannot_record`
- **AC-6** A decision changed again after its fix was named is still to fix. Verified by:
  `SPHarness/tests/test_review_ledger.py::test_a_change_after_a_recorded_fix_is_still_to_fix`
- **AC-7** "Changing a settled finding" of `implement-cases.md` gives the step with `--fixed`. Verified by:
  `SPHarness/tests/docs/test_on_demand_docs.py`
- **AC-8** `adversarial-review.md` says the same rule. Verified by: a manual check of its two passages.

## Decisions

| ID | Decision | Why | Rejected |
|---|---|---|---|
| D1 | The agent names the findings that it fixed; the stop records those as done, and no other (the user's choice, at the alignment check). It replaces the rule that the user chose in the review of #96, "done when code was committed since the last round" | the only rule that is true in the three cases | `set` stores the commit at which it reopened the finding: F-008 stays wrong, and a commit of something else after the change still counts as the fix. Every accepted finding done once anything is committed: F-012 gets worse |
| D2 | It is said on `close-round`, `--fixed` with the IDs (planner's call) | the step comes right after the commit, and before the question, which must be true too | on `cap --decision finish`: the question is already asked; a command of its own: one more step |
| D3 | A fix with no commit may be named; code not committed is refused (planner's call) | a fix may need no change, and the script cannot tell; uncommitted work would be lost to the record | asking for a commit since the change |
| D4 | One rule in every lane, the loop closed or not (the user's choice, at the alignment check) | the same false records are reached there, from the same cause (found by the review of this diagnosis), and one rule is less code than three | the product loop's stop alone, the two other places left wrong and written down as known |
| D5 | A fix named holds as long as the finding stays accepted and no check finds it still present, and a fix of an earlier round that no review checked can be named too (orchestrator's answer, on a finding of the code review; it rests on D1 and D4) | the same record was false after a factory loop's last review gave no answer | a stop leaves every unchecked fix as a follow-up, or as a breach kept |
| D6 | In a factory loop whose reviews are over, nothing is asked once every fix is named: `next-round` answers `fix-then-finish` with no finding, `cap --decision fixed` ends the loop, and the PR comment says that the last fixes were not reviewed (the user's choice, on a finding of the code review about the principle "The user decides what matters, and only that") | the question had two answers that do the same thing | keeping the question, the principle knowingly broken |

## Notes for the implementer

- After "one more round", `next-round` answers `review` as soon as code changed, even with a finding still to fix: that
  round reports it as still present. It is not a false record, and is not changed here.

## Progress

**The red run**, before any change of the script, with the plain `close-round` in tests 1, 2 and 5 (Repro strategy). Each
one fails on the wrong record that was diagnosed:

```text
____ test_a_stop_records_as_done_what_the_agent_said_it_fixed ____
    assert "F-002" in to_fix and "F-001" not in to_fix and "F-003" not in to_fix
E     'F-003' is contained here:
E       Round 4 reached the cap of 4 rounds with F-002 (other), F-003 ([discuss] Principle: it writes outside its directory)
____ test_a_fix_committed_during_the_triage_is_done_at_the_stop ____
    assert _still_to_fix(led) == ""
E     + Round 4 reached the cap of 4 rounds with F-001 (a title), F-002 ([discuss] Principle: it writes outside its directory)
____ test_a_change_that_nobody_fixed_is_left_behind_by_the_stop ____
    assert "F-001" in _still_to_fix(led)
E   AssertionError: assert 'F-001' in ''
____ test_a_change_on_a_closed_loop_is_done_only_when_named ____
    assert _unfixed(led) == ["F-001", "F-002"]
E   AssertionError: assert ['F-002'] == ['F-001', 'F-002']
____ test_a_factory_stop_leaves_only_what_was_not_fixed ____
    assert "F-001" in to_fix and "F-002" not in to_fix
E     'F-002' is contained here:
E       Round 2 is the last review of a factory task: F-001 (a title), F-002 ([discuss] Principle: it writes outside its directory)
============================== 5 failed in 4.99s ===============================
```

(`_still_to_fix` gives what the question calls still to fix; `_unfixed`, the candidates `unfixed-at-stop`.)

**Beyond the letter of the fix plan**, in the planned files:

- `cap --decision fixed` writes `fixed_round` on every finding still accepted, and `_left_behind` no longer reads
  `"decision": "fixed"`. Its use and its answer do not change. Without it, a finding that the user changes after a factory
  loop was closed that way, and that nobody fixes, was still lost from the follow-ups, against D4 (one rule, the loop closed
  or not). `test_a_change_on_a_closed_factory_loop_ends_with_the_same_finish` proves it, and
  `test_set_changes_a_settled_finding_as_often_as_the_user_wants` names its last fix.
- The option that stops the loop said of a stop that keeps a breach "the others are a follow-up", which would be false of
  a finding named as fixed: it names those that it leaves, and so does the "finish" of a product loop.
- In a product loop, a finding accepted in an earlier round, never checked and never named, was left out of the stop by a
  condition older than this story: D4 holds there too since the second round of the code review
  (`test_a_product_stop_leaves_the_unchecked_findings_that_nobody_named`). `next-round` first asks the agent, in its
  `hint`, for the names of the fixes made in the normal loop.
- `SPHarness/tests/agents/test_finding_rule.py`, not in the plan, held the page to the old rule ("a finding the user
  changed after the stop is not one"): it now holds it to the new one.
