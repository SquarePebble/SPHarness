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
