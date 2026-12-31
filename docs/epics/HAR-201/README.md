# HAR-201 — A project that already lives adopts the harness, and its principles are written with its user

The documents of the epic [#201](https://github.com/SquarePebble/SPHarness/issues/201).
Its issue holds the goal, the decisions and the tasks in order; this page holds
what led to them.

- `README.md`, this page: the discussion, what was ruled out and why, what the
  reviewer of the cut changed, and the trial that follows the tasks. It holds
  decisions: read it whole.
- `ledger.json`: the ledger, read through `epic_ledger.py`.

## Where it comes from

The harness was put so far in projects by the hand-made steps of
`SPHarness/docs/install.md`. Reading two projects that already live, of very
different sizes, showed what those steps leave out:

- everything "the project writes" is written by hand, guided only by the
  `missing:` lines of `check_project.py`;
- nothing reads what the project already has: its instructions for agents, its
  long-lived branches, its own release, the automations that start an agent from
  an issue, its other contributors and tools;
- the install is committed on the main checkout, which a project that forbids
  direct commits on its development branch cannot do;
- the principles page is required and only checked for existence, though an
  agent stops on a breach of it and a reviewer answers for it in every review.
  An adoption can pass with a hollow page.

## The way in, as the user decided it

1. One shell line, in the project: it adds the harness and runs the adoption's
   script. The user finds it on the page that GitHub shows for this repository.
2. One command, in a session of the project. The interview on the principles
   comes first; the user's other decisions follow; the session writes the
   minimum and takes the pull request to its merge.
3. The project's own tasks, through the pipeline, for everything else. They are
   also the first real use of the pipeline in that project.

## The interview

The user asked for it in these terms: the page that says what the project is at
a high level, its values and what matters most must be filled by questions, with
the help of the session and of what it read of the project. The session comes
with a draft; the questions correct it. The test between a principle and a code
rule is whether the user wants to be stopped and asked each time an agent goes
against it. The order of the principles is asked by real conflicts, two
principles at a time.

## What was ruled out, and why

- **An adoption that does everything at once** (moves the docs, retires the
  former process in the same pull request): too long to read, and outside the
  pipeline's reviews. The minimum, then tasks.
- **A Claude Code plugin for the first step**: it would give the command in
  every project with no line to copy, but adds a second distribution channel to
  publish and maintain. Not for now; the user may come back to it.
- **A light task for a revision of the principles**, with no review loop, as the
  move of the harness has: first chosen, then ruled out by the user. A change of
  principles weighs on every later task, and the review must show what it
  changes.
- **`target:factory` for that task**: the user first thought of it. Kept as
  `target:product`: `targets.py` classes the page as product, and in a product
  plan the reviewer that answers for the principles also reads the code where
  the tasks land, so it can say what a new principle goes against.
- **"Accepted by the user" as the fate of existing code that goes against a new
  principle**: the rules know no such standing acceptance, a yes covers one
  story. An exception is written under the principle, on the page.

## What the reviewer of the cut changed

- The adoption's session ended on an open pull request that no command of the
  harness can merge, the main checkout left on the adoption's branch. Its task
  now goes to the merge and back to the base.
- A `verify.sh` that refuses everything, and a rules page made of its required
  sections, passed the project check. The check now names every file that is
  still its skeleton.
- The script's first condition, a clean tree, refused its own first run, since
  the line adds the harness before it. And "no file where the harness writes"
  refused the very projects the epic is for.
- The agents' rights were in force before the user had seen them. They are
  shown, and need a yes, before they are written; the script gets no right of
  its own.
- The inventory of what the project already has moved from the script's task to
  the session's task, its only reader.
- The check of the page's form comes after the interview exists, so that its
  upgrade note can name the way to correct a page.
- The line reaches the `README.md` that GitHub shows only with the last task:
  before, it would lead to a command that does not exist.

## The phone

The first line is typed at the computer, which goes against principle 7. The
user accepted it for that line alone (decision 9 of the issue). The task of the
session says which of its other steps need the computer, and asks before one
stays so.

## Tasks that joined later

- **#209**, a follow-up of #203: six rare cases where the advice that the
  adoption script prints does not work. It joined on the user's yes, so that the
  release holds it.
- **#216**: the finish merges only code that the local gate has passed, on a
  branch brought up to its base. It came from the study of what a larger project
  needs before it adopts the harness: a project whose CI does not run every
  test. The rule is the same for every project, with no new setting; the base
  "has not moved" when only neutral paths arrived on it. The release and its
  reminder were left for later, on the user's word. #205 does not wait for it.
- **#221**, a follow-up of #216: a test of the harness that fails at random. It
  joined on the user's yes, to be fixed before the release: the harness's tests
  run in the CI of every project that adopts it, and a red run now stops a
  finish.
- **#220**, a follow-up of #216: seven rarer cases where the finish's message on
  a project's own submodules is incomplete or misleads. It joined on the user's
  word.
- **#222**, asked by the user after the practice adoption of #205: a session of
  a project files an issue on the harness, on the user's yes. It joined on the
  user's word, to be in the release before the trial on real projects.
- **#223**, a follow-up of #205: two rare cases of the adoption, a push that
  cannot work and signed commits that stop it. It joined on the user's word.

## After the tasks

A release follows the last merge at once: the line takes the harness from
`release`. Then the user tries the adoption on a first small project, then on a
larger one with long-lived branches and a former process of its own. That trial
is no task of this repository. What it finds comes back as issues. An issue may
name the project that a defect or an example comes from, as principle 8 allows
and as the user said on 30 December; it holds no private detail of that
project, and nothing of it enters what the projects receive.
