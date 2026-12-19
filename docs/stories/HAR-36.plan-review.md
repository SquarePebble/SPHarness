# HAR-36 — plan review

## Round 1

| ID | Reviewer | Category | Finding | State |
|---|---|---|---|---|
| R1-1 | scope-guardian | improve | `test_a_step_that_cannot_start_is_a_failed_step` is the only proof of the `error` that the real run gives when its step cannot start, and that nothing is then committed or tagged; D8 promises to keep such a guard. | resolved: the test stays |
| R1-2 | scope-guardian | clarify | The story does not say why `test_check_project.py` still syncs its project for every test, a cost the issue names. | resolved: D3 gives the measured cost, 0.05 s a test |
| R1-3 | scope-guardian | discuss | The comment on #14 (D12, AC-9) is not asked by the issue: keep it or drop it. | resolved: planner's call, kept. It changes no behaviour; #14 could otherwise cut the last proof of a row; the three slices before did the same, and it is posted on the user's yes |
| R1-4 | scope-guardian | discuss | The serial time of the six modules (D11, AC-8) goes beyond the measure the issue asks for: keep it or drop it. | resolved: planner's call, kept, with the figures of `Problem` as its "before", so that one run is added |
| R1-5 | concrete-planner | improve | Cutting the `new file` case of `test_work_is_left_as_it_is` removes the only proof that a submodule holding only an untracked file is not moved. | resolved: folded into `edited`, which leaves both files |
| R1-6 | concrete-planner | clarify | The command of the serial time is not given, nor whether the table of `Problem` is its "before". | resolved: D11 says both |
| R1-7 | dev-proxy | improve | The tests named for `test_the_render_of_next_step_warns_on_a_bad_base` do not prove that `next_step.py` says why a render failed. | resolved: the test stays |
| R1-8 | dev-proxy | clarify | The run without xdist is raw `pytest` on whole modules, which the method's pages do not allow; the story does not say it is an exception. | resolved: said in `Notes for the implementer`, with when to start it |
| R1-9 | dev-proxy | clarify | Hypothetical: the row of `test_a_green_measured_run_checks_the_floor` does not say that its case `100.0000` is the only proof that a floor of `100.00` is accepted. | rejected — hypothetical |

story_hash: c4e6599858cefbe4eb3cab743b0ad818ffe96023

## Alignment check

| Question | Answer |
|---|---|
| How far should this cut go? | One proof for each promise: matches the story. No planner's call reopened. |
| When two commands share the same code, is one test enough? | Yes as the general rule, with one exception: an action that cannot be undone keeps its own refusal tests on the real command. Integrated: D13, AC-10, AC-11; a durable decision, recorded in `SPHarness/docs/rules.md` by this task. |
| What if the full test run barely gets faster? | Accept a small gain (D14), and add to the comment on #14 that its planner should first measure what sets the wall-clock time (D12). |

story_hash: d26d10db055ca3e271a6a3e493aeb68f5ade4352
