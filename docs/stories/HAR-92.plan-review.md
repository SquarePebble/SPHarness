# HAR-92 — review record of the diagnosis

## Round 1

2026-12-23. Reviewers: sph-diag-root-cause-skeptic, sph-diag-fix-minimalist. Both hold the causal chain and find no
breach of a principle; nothing critical, no redesign.

| ID | Reviewer | Category | Finding | State |
| --- | --- | --- | --- | --- |
| R1-1 | root-cause-skeptic | improve | No evidence for a `working` session with no process, nor for sessions lost with Claude Code's supervisor; a copy there would leave the phase behind "launch again in a moment" for good | resolved — Evidence 4 says what was not tried, and that the documentation gives those as `failed` or `stopped`, out of the plain listing; the refusal gives a way out, `claude attach <id>` (Fix plan 2) |
| R1-2 | root-cause-skeptic | improve | The proof that a true wake prints the job's id is a session stopped by `claude stop`, not a retired one | resolved — Evidence 3 and 5 quote the incident's own listing and wake; the wake with a message is AC-5.1, run as soon as the code is there |
| R1-3 | root-cause-skeptic | improve | `leader_address` also reads `open_sessions`: a leader whose name a retired session carries is no longer refused, and its phase's questions may go to the offline entry | resolved — in the blast radius; AC-5.4 checks where such a message goes, and says what to do if it goes astray; `epic_session.py` no longer makes such a pair (D4) |
| R1-4 | root-cause-skeptic, fix-minimalist | improve | `claude rm` leaves the copy's conversation, which the desktop app lists as a second phase | resolved — it is marked archived (Fix plan 2, AC-2, AC-5.3) |
| R1-5 | root-cause-skeptic | clarify | The second red test fails today at "already running", not on the copy | resolved — it reaches the wake on today's code (Repro strategy) |
| R1-6 | fix-minimalist | improve | The refusal after a copy could print the line that resumes by hand, which would make another copy | resolved — the "Not started" form, asserted by AC-2 |
| R1-7 | fix-minimalist | improve | A phase that no record holds, once retired, is no longer named by a led launch nor by `epic_state.py` | resolved — in the blast radius; `led-phase.md` corrected (AC-4) |
| R1-8 | fix-minimalist | improve | Docstrings and a limit of `harness.md` that the fix makes false are missing from the files | resolved — added to the fix plan |
| R1-9 | fix-minimalist | clarify | A third fake has no `pid`, and a default `pid` would turn `test_sweep.py`'s stopped entry into a running one | resolved — Notes for the implementer |
| R1-10 | fix-minimalist | clarify | AC-5.1 reads as a wait of one hour, when it is usually eight | resolved — the line of the log says when; two sessions already left idle |
| R1-11 | fix-minimalist | discuss | `epic_session.py` would start a second, blank session beside an epic's retired one: keep the plan, keep today's answer, or wake it | resolved — keeps today's answer (D4): the plan's option gives two leaders for one epic (planner's call) |

story_hash: 37deb4e18306f4c9672a639d3f088fdff38c79ae

## Check after round 1

The delta auditor alone. No finding to verify; no regression, no scope drift.

| ID | Reviewer | Category | Finding | State |
| --- | --- | --- | --- | --- |
| R1-12 | delta-auditor | clarify | AC-4 has `harness.md` say that running means having a process, without the exception of an epic's session (D4) | resolved — the exception is in AC-4 |

story_hash: a98d9f71ccc2c54b7f2d5b1f3b98cb6a92519a21
