# The harness's principles

What every task respects. A task that goes against one is the maintainer's
decision, never an agent's. When two of them conflict, the first one wins.

1. **The user decides what matters, and only that.** A real choice is always
   theirs; a question whose answer is obvious is never asked.
   - Forbids: an agent that decides something the user would want to decide; a
     question with one sensible answer.
2. **Nothing that matters is merged or lost without the user knowing.**
   - Forbids: a merge, a deletion or a dropped piece of work that the user was not
     told of; a warning that hides in a long output.
3. **It does not reinvent the wheel.** What Claude Code, or a well-maintained library
   or tool, already does well enough is used, rather than built again.
   - Forbids: building a mechanism that an existing one covers for most of the need.
4. **It is pleasant to use.**
   - Forbids: needless steps, needless waits, needless reading.
5. **Its users keep understanding how things work.** It helps them, as well as it
   can, to know their project and the way work is done on it.
   - Forbids: a decision or a change that the user cannot follow; a process that only
     an agent understands.
6. **It moves with the state of the art.** It evaluates itself, follows the new models
   and the new possibilities, makes progress, and takes every project that uses it
   along.
   - Forbids: a design that ties it to one model or one tool for good.
7. **Everything can be followed and decided from a phone.**
   - Forbids: a step that needs the computer's screen; a decision that cannot be read
     and answered on a phone.
8. **It names no project that uses it in what the projects receive**: its code, its
   pages, its prompts and its tests. Elsewhere, a project is named only to say where a
   defect, an idea, a feature or an example comes from, and only in an issue, in the
   pull request of its task, its commit messages included, in the story of that task and
   its review records, and in the documents of an epic.
   - Forbids: in what the projects receive, a name, a path, a detail or an example
     taken from one of them; the name of one in any other place than those above; and,
     everywhere, the path on a machine of a project that uses it, or a private detail.
9. **Its tests prove what is relied on, not lines.** A test exists because a user
   or a project relies on what it proves: a contract, a rule of the method, a
   failure that happened.
   - Forbids: a test written to cover a line or to hold a coverage figure.
10. **It is self-contained, and so is the project.** The harness runs on its own
    interpreter and its own packages, from the first line of each of its scripts, whatever
    the `python` of the project or of the machine is, and even when there is none. What
    belongs to the project runs in the project's own environment, with its own tools.
    - Forbids: a script of the harness that is started by the project's or the terminal's
      Python, even to pass to its own, or that loads a package from there; a project's
      script that runs on the harness's; asking a project to change its tools for the
      harness.
    - Except: the commands that build the harness's environment, which any `python3` may
      start; a move from one version of the harness to another, and the sessions that were
      open before it, which still use the commands of the former version; the check of the
      CI that installs no package on purpose, to keep its token apart; this repository's
      own scripts, those outside `SPHarness/`, which may run on the harness's environment.
