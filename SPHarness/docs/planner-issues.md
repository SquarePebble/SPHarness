# The uncommon steps of a planning session

Read on demand by `sph-create-plan` and `sph-diagnose-task`. Their prompts
say what to do at every step of their phase, and name a section of this
page with the case that calls for it; this page holds their uncommon
steps: an issue they file or close, and a story they finalize before a
review has read it.

## Filing an issue

For a follow-up (the alignment check), only on the user's yes, and for
the Iceberg issue of a bug.

The title goes in single quotes (a `'` inside it is written `'\''`) and
the body in a temporary file, so that the shell expands neither
backticks, `$` nor quotes:

```bash
SPHarness/sph SPHarness/scripts/create_issue.py --title '<title>' --body-file <file> --labels "<labels>" --parent <N> --blocked-by <M>
```

`--parent <N>` makes it a sub-issue of the task. Drop `--blocked-by <M>`
when the issue is free to start. Read the JSON the command prints, not
its exit code alone:

- **0** — filed and linked: write `issue_number` next to the story's
  entry.
- **3** — the issue exists (`issue_number`) but a link failed. Retry
  once with
  `SPHarness/sph SPHarness/scripts/issue_links.py add --issue <X> --parent <N>` (plus
  `--blocked-by <M>`), and tell the user what is still missing.
- **1** — nothing was filed: say so, and keep the entry without a
  number.

When `issue_links.py add` prints `failed` links (exit 1), show them with
their `detail` and keep the issue's number: the script never re-parents
an issue that already has a parent.

### Do not file twice

A previous run may have filed the issue and stopped before writing its
number in the story. Before filing, look for it:

- **a follow-up** — an open issue with that exact title whose body opens
  with `Follow-up of <prefix>-<N>`:
  `gh issue list --state open --search '"<title>" in:title' --json number,title,body`
- **the Iceberg issue** — an open issue whose body holds
  `Supersedes #<N>`, with exactly that number; not by title, which a
  re-run may word differently:
  `gh issue list --state open --search "\"Supersedes #<N>\" in:body" --json number,title,body`
  Take the oldest (lowest number) when several match.

When one exists, adopt it: link it with `issue_links.py add`, as above,
instead of filing a second. Any other match — closed, another title,
another task — is ignored.

## Leaving a bug without a fix

`sph-diagnose-task` ends without a fix in two cases. Both abandon the task, as
`/sph-abandon-task` does: its question, which says what is lost, takes the place of
"Finish the task?". A fix may already have been tried, the user coming back to
diagnose after its review: its pull request, when it is open, is named in the
question and closed unmerged.

- **Superseded** — the Iceberg issue replaces this bug. Close this issue
  as not planned, with a comment that links the superseding one
  (`gh issue close <N> --reason 'not planned' --comment '<the comment>'`, a `'` in
  it written `'\''`). The superseding issue's body is the durable record of the
  diagnosis.
- **No defect, or cannot diagnose** — works as intended, a duplicate, or
  the evidence is exhausted. The user decides: close the issue, by the same
  command, with the rationale as its comment, or leave it open, awaiting evidence
  (`--keep-issue`, so that the question does not ask it again). Either
  way, first post the diagnosis so far as an issue comment: cleanup
  removes the worktree that holds the story.

**The commit.** When no story was written (an early exit), skip the
commit: the issue comment, or the superseding issue, is the record. The
line printed before the abandon is then
`✅ Diagnosis posted to the issue (no story file).`

**Always as not planned.** Closed as completed, the issue would say that a pull
request fixed it: when an earlier one of the same branch was merged, the abandon
would take it for the task's, and refuse.

## Finalize before a review

"Finalize" on a story that no round has read as it stands starts a
review by itself. The one way out is the user's explicit word, in any
words, to finalize without a review. Then, in this order:

1. write a row of the story's `Decisions` saying that the user skipped
   the review;
2. record it, once the row is in the story, whether or not a round or a
   check is open:

   ```bash
   SPHarness/sph SPHarness/scripts/plan_review.py note --issue <N> --review-skipped <<'SKIPPED'
   <what the user said>
   SKIPPED
   ```

3. do its `next`: the alignment check, or first the question about a
   finding still open.
