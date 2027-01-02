# The uncommon steps of an implement session

Read on demand by `sph-implement-task` and `sph-implement-setup-task`,
and by `sph-diagnose-task` and `sph-update-harness` for their finish. Their prompts say what to do
at every step of their phase, and name a section of this page with the
case that calls for it; this page holds their uncommon steps: the
follow-ups offered at the end of the review loop, a change of a finding
already decided, a review that the user stops, and a finish that is blocked
or asks a question.

## Offering the follow-ups

At the action `done` of the review loop, when
`SPHarness/sph SPHarness/scripts/review_ledger.py followups --issue <N>` lists
`candidates` or `malformed` lines. Then, in this order:

1. **Sort the `candidates`.** Recommend filing the ones with a concrete
   effect (wrong behaviour, a risk, a missing check, a broken rule), and
   group into one issue those that share a cause and land in the same
   area (`product` / `factory`). Recommend dropping, each with a
   one-line reason, the cosmetic and speculative ones and those an open
   issue already covers
   (`gh issue list --state open --search '<keywords>' --json number,title`
   → "tracked by #Y"). A `user-follow-up` candidate is recommended for
   filing: the user already chose it. So is a candidate whose `source`
   is `sph-review-fit-auditor` and whose `verdict` is `CONFIRMED` (a
   broken rule, a duplicate, a leftover, a simpler or cheaper form): it is
   neither cosmetic nor speculative.
2. **Show the drafts, then ask once.** For each issue to file: its
   title, its kind (`bug` when an item is a defect, else `feature`) and
   a body that is understood without opening the task —
   `## Why this exists` (the facts of each item: for a finding its
   round, `where`, `evidence`, `reproduces_when` and `note`; for a
   discovery its `line`), `## Scope`, `## Done when`. Then the
   recommended drops with their reasons, and the `malformed` lines, for
   information ("not offered — fix the line in a later commit"). Ask one
   question (decision format): "file the <k> (recommended)" / "not yet"
   — or, when you recommend filing none, "confirm the drops
   (recommended)" / "file some". A free answer may move a key between
   file and drop, or regroup. With no candidate there is nothing to ask
   and nothing to record: the action `done` goes on with `finish`.
3. **Record every candidate** as the user answered, one command per
   issue and one per group of drops; on "not yet", the issues you would
   have filed are dropped with that reason. The first command files the
   issue as a sub-issue of the task, or adopts the one an interrupted
   run already filed; add `--target <product|factory>` when discoveries
   land outside this task's area:

   ```bash
   SPHarness/sph SPHarness/scripts/review_ledger.py followup --issue <N> --keys <K1,K2> --title '<title>' --kind <bug|feature> <<'FOLLOWUP_BODY'
   <body>
   FOLLOWUP_BODY
   SPHarness/sph SPHarness/scripts/review_ledger.py followup --issue <N> --keys <K3,K4> --drop '<reason>'
   ```

   A filing that fails records nothing: show the error to the user and
   ask whether to try again or drop it.

Then the action `done` goes on with `finish`, as the prompt says.

## Changing a settled finding

When the user changes a finding listed as settled — in the `settled` of
`triage` or of `finish` — or their own decision on a finding, a "skip" or
a follow-up included, until the merge, the loop closed or not. In this
order:

1. `set`, as for an answer of the action `triage`;
2. make the change, or undo the fix, and commit it like a review fix,
   with the fixes still to do;
3. `close-round --fixed <F-x,F-y>`, with every accepted finding whose fix
   is committed, the changed one and the others: one that is not named is
   recorded as not fixed. Without `--fixed` when there is none, as after a
   fix that was undone. In a factory task, a finding that is in the
   `unchecked` of `next-round` and was fixed after the last round is named
   with `--fixed-late`, in place of `--fixed` or beside it: the pull
   request's comment then says that no review read its fix;
4. `next-round` and its action, down to the same offer to finish.

A finding that is fixed, and that `followups` lists or the question of
`next-round` calls still to fix, was not named: run step 3 again with its
ID.

While a round is being reviewed, first finish recording it (`add`), which the
command of the round does at its end: `set` refuses a round whose findings are not added yet.

The same steps record the user's no to any accepted fix — one whose fix
would change the user's surface, for instance: `set` takes an accepted
finding however it was accepted. They record the user's "fix" of a finding
that they had skipped or left for a follow-up too; an issue already filed
for it stays, and the user is told so. A finding that a default or the
verifier rejected, and that the user never decided, is refused.

## Stopping the review

When the user stops the review, in any words, whatever the loop is doing: a
round that runs, a fix to make, findings that wait for their answer, no round
yet. The answer to a question of `next-round` that offers the stop is not this
case: do the `then` of its option. In this order:

1. End the round's background command when one runs. What it did is not
   recorded, and the next step discards the round.
2. Commit a fix that is finished; ask what to do with one that is not.
3. Record the stop, `--fixed` naming every accepted finding whose fix is
   committed, and left out when there is none:

   ```bash
   SPHarness/sph SPHarness/scripts/review_ledger.py cap --issue <N> --decision finish --fixed <F-x,F-y> --note '<their reason>'
   ```

   An accepted finding that is not named is left unfixed, and one that still
   waits for the user's answer is left for a follow-up: both are offered at
   the end.
4. A refusal with `breaches`: a principle is still broken, which only the
   user accepts. Show each breach, then ask about it, naming its principle:
   "fix it" or "keep it: the principle is knowingly broken here". Do what the
   `hint` says for their answer, then run the same command again.
5. Do the `next` of the answer: `done`, whose summary goes to the pull request.
   It says what no round read.

"Review again" opens a full round afterwards, once `finish` is done.

## A finish that is blocked or asks

When the JSON of the `sph-finish-task` sub-agent has the `status`
`blocked` or `question` (`sph-update-harness`, which fixes nothing itself,
acts on `blocked` as its own prompt says). When the orchestrator of a led phase
runs the finish, it asks the user the `question` itself, and sends the phase the
JSON of a `blocked` one, in an `[orchestrator]` message:

- **`blocked`** — nothing was merged or removed. Say what blocks, from
  the sub-agent's answer, and fix it in this session; in an implement
  session, as a review fix is fixed: a failing test first when code
  changes, the gate, a commit, a push. After a conflict with the base, run
  `next-round` and do its action, down to `finish`, before anything else:
  what was solved by hand is code that no round read. **A red local gate** comes with
  its verdict, the file of its whole output and, when the base had been merged for it,
  the commands that merge it here: the finish undid its own merge. Run them, see the
  failure with `verify.py --commit`, fix it, commit and push, then run `next-round`
  and do its action too, for the fix is new code. **A submodule of the project that the
  base changed** is brought in by hand, with the commands of the message, in their order,
  when it gives any.
  They are given when each one keeps its place, for a new version or a new address. When
  one moves, goes or is replaced, the message says what happens and gives no command for
  it: once the work that it names is saved, bring each folder to what the project
  records. A folder is deleted on the user's word only: show them what would be lost,
  the files that git ignores there. A checkout that stops names the ignored files that
  the new version tracks: show them, put them aside as the user decides, then run the
  commands again. When a version cannot be fetched, the message gives the addresses that
  were asked, and no command: run the finish again once the version can be had. After a
  conflict, the message says what the base did, and gives no command. A folder that
  plain files replace is moved out of the way before the merge. Once the conflict is
  solved, bring each folder in line with what you kept, before any `git add -A`, which
  would record its former version again. **A submodule left at its former version**, or
  in its former folder, by a merge by hand is no file to commit: bring it in line as the
  message says, or `git add` it only when the task moves it. Then
  ask "Finish the task?" again. A changed base has its own steps, below, and so does a finish with
  nothing to merge.
- **`question`** — ask the user its `message`, with the `answers` as the
  options. Then spawn the sub-agent again with the `run` command of the
  answer chosen as `<command>`; a `null` command means stop and leave
  everything as it is.

**Nothing to merge**: the task has no pull request, or a closed one. The finish
changes nothing and abandons nothing. Ask the user which they want: open the pull
request (`create_pr.py`, or `gh pr reopen <N>` for a closed one), then "Finish the
task?" again; or abandon the task, by following
`.claude/commands/sph-abandon-task.md` in this session.

**A changed base** (`base-changed`): the pull request no longer goes to its task's
base, and its green checks may be those of the base before. The message gives
both bases and the ways out, with their commands.

1. Ask the user which base is right: where a task lands is theirs. Ask
   nothing when the message leaves one way out: take it, and say why. When the old
   base is gone from GitHub, "Finish the task?" names the new one. With neither
   base left, ask which branch the pull request goes to.
2. The new base is right: merge it, or make the empty commit, and push,
   **before** you change the label. When the message says that this base changed
   submodules of the project, bring their folders in line after the merge, before any
   `git add -A` and before the push. The label is what lets the merge through: set
   first, an interrupted session would leave the old checks good for a merge. Every
   gate run from now on, as after a conflict with the new base, is
   `GITHUB_BASE_REF=<new> SPHarness/sph SPHarness/scripts/verify.py --commit`: without it, the
   gate takes what the new base brings for the task's own changes, even for ten
   minutes after the label is changed, since it keeps the labels it read. Then
   change the label, and open a full review round yourself, by the action `review`
   with `--force-full`, in every lane: the pull request is now a change to another
   branch, and `next-round` does not always say so. Go on with its `next`, down to
   `finish`.
3. The old one is right: give it back to the pull request, and push a commit if one was pushed
   since the change, whose checks ran for the other base.
4. Ask "Finish the task?" again.

An issue with two `base:` labels, or an unusable one, is `blocked` too: ask the user
which base is right, unless only one can be. When it is the one that the pull request
goes to now, its checks may be those of a base before it: do step 2, whose label
change is to leave the issue that label alone. Else leave the issue the right label
alone: the finish then refuses the pull request as one whose base changed.
