# The interview on the principles

Read this in three cases: a plan comes to change
`docs/product/principles.md`, at whatever moment; its story holds the line
`Interview: next step <n>`; or an adoption, the session that puts the harness
in a project, writes that page for the first time. Each is a *caller* of this
protocol.

What the principles are, and who may go against one, is in
[rules.md](rules.md), "Sources of truth". The page weighs on every task: an
agent that sees a breach stops and asks. So it is found with the user, by
questions that correct a draft, and it holds only what is worth that stop.

## The form of the page

```markdown
# The principles of <the project>

<One or two sentences: what the project is for, and for whom.>

1. **<Title>.** <The principle, in a sentence.>
   - Forbids: <what an agent must not do because of it>
   - Except: <the case where it does not hold>
2. **<Title>.** <…>
   - Forbids: <…>

## The spirit

<A direction: what the project leans to when no principle decides.>
```

- All the principles are in the first numbered list of the page, with no heading
  between them: `check_project.py` reads that list, up to the next heading, and
  refuses one where a principle does not open with its title in bold.
- The title is what a question names, and what a `Principle accepted:` line
  repeats: a few words that say the principle by themselves.
- `Forbids:` is always there. It says what stops an agent, concretely enough for
  a reviewer to quote it beside the line that breaks it.
- `Except:` is there only when the principle has an exception.
- The order counts: when no way respects two principles, the first one wins.
- `## The spirit` is there only when the user has something to say in it. It is
  outside the list, so no review reports it.

## Two depths

- **The whole interview**, when the principles are the subject: an adoption, or a
  task about the page itself, set up by `/sph-principles` or not, such as the
  follow-up of a task that left a principle for later. All the steps below.
- **The short form**, for a principle that a task adds or changes in passing:
  its wording (step 4), its place in the order (step 5, for this principle
  alone), its impact list (step 7), then a yes on the final text of this
  principle alone, which stands for the read-back (step 8). An exception that
  the impact list added is in that final text.

## The interview

**Before the first question**, read the page as it is, the project's
instructions (`AGENTS.md`, `CLAUDE.md`, `docs/project/`), its README, its code,
its recent stories and its open issues. Come with a draft of the page, which the
questions correct, and say how many steps there are.

**Every step is gone through, and only what is open is asked.** A step that the
page and the project already settle is shown in one line, in the text of the
next question, with what settles it. The user may reopen it. An adoption shows steps 2 to
6 as one draft first, which the user takes or goes through ([adoption.md](adoption.md),
"The interview").

1. **What the project is for, and for whom.** The one or two sentences that open
   the page.
2. **The strong rules that are already written.** Each one found in the
   instructions is a principle or a code rule, by one test: "do you want to be
   stopped and asked each time an agent goes against it?" Yes: a principle, and
   the question says which file the rule leaves. No: it stays a code rule, where
   it is.
3. **What is written nowhere.** What the user would refuse in a pull request
   though no page says it: draw it from the past stories, the reverted changes, the
   issues, then ask what is missing.
4. **What each principle forbids, and its exceptions.** A principle with nothing
   to forbid stops nobody: it belongs to the spirit.
5. **The order.** For two principles that can conflict, show a real case of the
   project where they do, and ask which one wins. Ask only for the pairs that
   are not settled, two principles at a time.
6. **The spirit.** The direction that the user wants the work to take, with no
   stop attached.
7. **The impact list**, below. One of its outcomes, an exception, changes the
   page: it comes before the read-back.
8. **The read-back.** The whole page, tried on two or three past decisions of the
   project: for each, what an agent holding this page would have done, a stop, a
   question or nothing. The user's yes on the page closes the interview.

A correction, at the read-back or before, goes back to the step that it
concerns, then to the impact list for what it changed, then to the read-back.

## The impact list

For each principle added, changed or moved, what goes against it today. Search
the code, the pages and the open issues; for a principle that moved, search what
was decided by the former order. Show the user the kinds of breach found, each
with an example and its count, and ask what becomes of each **kind**, never of
each line; the question says when a kind has places outside the product's paths:

- `fixed here`: the task corrects it. An open issue is corrected in its text, or
  closed;
- `follow-up`: an issue of its own;
- `exception`: it stays, and the page says so, in an `Except:` line under the
  principle. Under a principle that was there before, that line weakens it
  ("How it asks", below).

A table keeps it, one row for each kind:

```markdown
| Principle | What goes against it | The search | What becomes of it |
|---|---|---|---|
| <title> | <the kind>: <count>, such as `<path>:<line>` | `<the command that finds them all>` | `fixed here`, `follow-up` or `exception` |
| <title> | <the kind>: #<issue>, #<issue> | the open issues | `fixed here`, `follow-up` or `exception` |
| <title> | nothing found | <what was searched> | — |
```

- The search finds every place of the kind, so that the list stays short and
  anyone can run it again. When no command can tell them, the row names each place.
- It leaves out `docs/product/principles.md` and `docs/stories/`, which quote what is
  searched: with them, it would never come back empty.
- It holds no `|`, which would break the row of a table, here and in `Decisions`: write
  `git grep -n -e '<one>' -e '<other>'`, not a pattern with an alternation.
- A place that the user sets apart from its kind is named in the row, with what
  becomes of it.
- A principle that nothing goes against has its row too: it says that the search
  was made.

Nothing that others can see, an issue filed, edited or closed, happens
without the user's yes.

## How it asks

- **By the caller's own rules** for a question, with a concrete case of the
  project in each one, and the draft's answer among the options.
- **Removing, weakening or moving a principle is a breach of it.** The question
  names the principle by its old title, says that it is removed, weakened or
  moved, and what that lets through, in both depths. That answer alone gives its
  `Principle accepted:` line: a yes to the whole page does not. What counts as
  weakening or moving is in [rules.md](rules.md), "Sources of truth".
- **The read-back is read before it is approved.** A question card hides the
  message above it, so a plan first commits its story and pushes its branch, as in
  the last step of its prompt, with the message
  `<prefix>-<N>: the principles, to read back`, then gives the link to the story at
  that commit: `<url>/blob/<commit>/<story path>`, the `url` of
  `gh repo view --json url`. The question holds the link, the titles in their order
  and what changed. In the short form, the question holds the final text itself. An
  adoption shows the page itself, on its branch ([adoption.md](adoption.md), "The
  interview"), where a phone can read it.
- **In a led phase** ([led-phase.md](led-phase.md)), the text of a question names
  the principles by their titles and numbers none: a line that starts with a number
  would be read as a question. Each question of the interview has
  `Whose: the user's` and `Always the user's: principle`.

## Where each caller keeps it

| | A plan | An adoption |
|---|---|---|
| The agreed text | the story: an entry of `Contracts`, word for word, in one fenced `markdown` block. The whole page when the principles are the subject; else the principle and its place in the order | the page itself, on the adoption's branch |
| Where the interview stands | the story, written after each step, from the first one on: the line `Interview: next step <n>` under `Open questions`, removed at the user's last yes | the first line of the page, `SPHarness skeleton: Interview: next step <n>`, committed after each step and removed at the user's last yes |
| A principle removed, weakened or moved by the user | the line `Principle accepted: <its old title>` in a row of `Decisions`, one for each principle | nothing: no earlier page is breached |
| The impact list | the story's section `Impact list`. Each kind that is `fixed here` has one acceptance criterion and one task. The criterion: its search finds no place left, but for those that the user excepted. For open issues, a named manual check | the issues below |
| What is not done now | `Follow-ups`, offered and filed as the planner's prompt says | an issue of the project, offered to the user, then filed (below) |
| A rule that becomes a principle | it leaves its old place for a link to the page, in the task, whatever the file (below) | an issue too: an adoption reorganizes nothing |

An adoption has no story and no task to be the parent of an issue. It files one,
on the user's yes, with the title in single quotes and the body in a temporary
file:

```bash
SPHarness/sph SPHarness/scripts/create_issue.py --title '<title>' --body-file <file> --labels "kind:<kind>,target:<target>"
```

**For a plan, also:**

- The page belongs to the product. A factory task does not change it: the
  principle is a follow-up labelled `target:product` ([rules.md](rules.md), "Doc
  maintenance"), whose own plan leads the interview.
- What the user agreed to change outside the product's paths, a rule that leaves
  its old place or a kind that is `fixed here`, is done in this task. Each file has
  its row of `Decisions`, which the implementer edits by without asking again:
  `Agreed outside the product: <path> — <the passage, or the search that finds it>`.
  It opens that passage alone, never the rest of the file, and only the user's
  yes to a question that named the file gives it.
- The review opens only once the last yes is given and the `Interview:` line is
  gone, whatever `plan_review.py next` answers before.
- The agreed text is the user's: no finding of a reviewer changes it without
  their yes, asked as above.
- A kind of breach, or a place, that a reviewer finds missing from the impact list
  gets its row at any round, never a note for the implementer: ask the user what
  becomes of it, as in "The impact list".
- The alignment check does not ask again what the interview settled.
