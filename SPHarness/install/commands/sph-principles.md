---
description: Write or revise the principles of the project (docs/product/principles.md) — sets a task up whose plan leads you through an interview, on the phone too. What you type after it says what to change; nothing is fine. Runs on the main checkout.
---

Set up the task that revises the principles of the project. Run it yourself, in
this session, without the `Agent` tool. Typing the command is the yes to the
setup and to its session: ask nothing before it. The interview is the plan's, in
its own session: do not start it here, and do not study the request.

1. Check the place: `git rev-parse --path-format=absolute --git-dir --git-common-dir`
   prints the same path twice on the main checkout. Elsewhere, say that
   `/sph-principles` runs in a session on the main checkout, give its path (the
   first line of `git worktree list`), and stop.
2. When `.claude/agents/sph-setup-task.md` does not exist, run
   `python SPHarness/scripts/render_agents.py` first.
3. Write the body of the issue in a temporary file: the user's request below, as
   given, then this line, alone when the request is empty:
   `The principles of the project, docs/product/principles.md, are the subject of this task: its plan leads the whole interview of SPHarness/docs/principles-interview.md.`
4. Run the setup, with a timeout of 300000 ms, for it starts the plan's session.
   The title is one line, about 80 characters at most, that says what changes, or
   `Revise the principles of the project` when the request is empty; the short name
   is `principles`, with a word or two more when the request gives them. Both go in
   single quotes (a `'` in one written `'\''`):

   ```bash
   python SPHarness/scripts/setup_task.py --new --title '<title>' --body-file <file> --labels "kind:feature,target:product" --short-name '<short name>'
   ```

5. Read its answer as `.claude/agents/sph-setup-task.md`, "4. Read the result",
   says, with one difference: this command has no question to go back to, so
   `Try again` runs the setup again, corrected.

User request: $ARGUMENTS
