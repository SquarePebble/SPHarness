# Upgrade notes

What a version of the harness asks of every project that moves to it,
beyond what [install.md](install.md), "Update", does by itself: a page
the project must write, a brick it must give, a setting it must change.
A version that asks nothing adds nothing here.

Each demand is one section below, its heading `## <title>`, its text in
generic words: what every project must do, and how it knows it is done.
A title names one demand, and is never used again for another: a project
learns the notes of a move by the titles that the new version's page has
and the old version's page lacks. A demand that comes back in several
versions is shown once. The page travels with each version, so a project
reads the notes of the version it moves to, whichever version it comes
from.

`/sph-update-harness` shows the new notes of a move before anything else, and
asks what to do ([install.md](install.md), "Move to another version"). A move made by hand
reads them here, in the new version's `SPHarness/docs/upgrade-notes.md`.

## Every `covers:` entry names a file that exists

In the frontmatter of the pages under `docs/product/`, each entry of `covers:`
must be the path of a file of the repository, from its root. An entry that
leads nowhere now fails the doc-drift check, before the commit and in CI,
wherever it points; until now, one outside the product's paths was ignored.
Correct the path, or remove the entry. An entry written `./path` or with a
doubled `/`, ignored until now, is followed too: a change of its file asks for
the page. It is done when
`python SPHarness/scripts/check_doc_drift.py --paths` prints no
`missing covers path` line.

## A task is abandoned by `/sph-abandon-task`

`/sph-finish-task` only merges: with no open pull request it refuses, and the
option `--cleanup-closed-pr` of `finish_task.py` is gone. Where a page, a prompt, a
script or a workflow of the project abandons a task by the finish, name
`/sph-abandon-task` instead. A project that has none has nothing to do. It is done
when a search of the project's own files for `finish-task` and `finish_task.py`
finds none that abandons a task.

## The principles page is a numbered list of titles in bold

In `docs/product/principles.md`, the first numbered list must be the project's
principles, all of them, with no heading between them, each opening with its
title in bold: `1. **<Title>.** <the principle>`. Until now the page only had to
exist; in another form, it now fails the project check, in the move and in the
project's CI. A page that is already so has nothing to change.

Correct any other page before the move, in a task of its own, labelled
`kind:feature` and `target:product`, which `/sph-principles` sets up in a
project that has this command. An issue that the move files for its notes has
another lane: leave the page out of it, and close it when it holds nothing else.
The principles are written with the user, by the interview of
`SPHarness/docs/principles-interview.md`, which asks only what the page does not
settle; a project whose version lacks that page reads it at
<https://github.com/SquarePebble/SPHarness/blob/release/docs/principles-interview.md>.

That task is done when the page is as the first paragraph says. On the new
version, `python SPHarness/scripts/check_project.py` then prints
`ok: docs/product/principles.md, its form`.

## The move to the launcher is made by hand

Every command of the harness now starts with its launcher, `SPHarness/sph`. A
project whose version has no `SPHarness/sph` moves by hand, once:
`/sph-update-harness` does not handle that move, nor a move back. First end or
abandon the tasks that are open: their sessions use the former commands. Then,
in a branch: `git -C SPHarness fetch --tags origin`,
`git -C SPHarness checkout <the version>`, `git add SPHarness`,
`python3 SPHarness/scripts/harness_env.py --setup`,
`SPHarness/sph SPHarness/scripts/sync_project.py`, and
`SPHarness/sph SPHarness/scripts/check_project.py`. Read the diff of
`.claude/settings.json`, commit everything and open the pull request. Once it is
merged, on each machine: push a commit made inside `SPHarness/` first, if there is
one, for git would leave it behind; then run `git pull`, then
`git submodule update --init SPHarness && SPHarness/sph setup`. It is done
when its last line there is `nothing is missing`. The
later moves are made by `/sph-update-harness` again.

## A command of the harness starts with SPHarness/sph

In the project's own pages, prompts, scripts and workflows, write
`SPHarness/sph SPHarness/scripts/<name>.py` in place of
`python SPHarness/scripts/<name>.py`. The former command still starts a script,
on a Python recent enough, with a warning, but no right allows it any more: an
agent that runs it may be stopped by a question. Two commands keep `python3`,
for they build the harness's environment: `harness_env.py --setup` and
`adopt.py`. Leave the past stories and the documents of the epics as they are.
It is done when
`git grep -nE 'python3? .*SPHarness/scripts/' -- ':!SPHarness' ':!docs/stories' ':!docs/epics' ':!.github/workflows/sph-harness.yml'`
finds these two alone.
