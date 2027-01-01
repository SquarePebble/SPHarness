# SPHarness

A development harness for Claude Code: from an issue to a reviewed, merged pull
request, with each project's own checks behind one interface.

- **To use it in a project**, type this line in a terminal, at the root of the project:

  ```bash
  git submodule add -b release https://github.com/SquarePebble/SPHarness.git SPHarness && python3 SPHarness/scripts/adopt.py
  ```

  It takes the branch `release`, which holds the harness alone, downloads the harness's own
  Python into the project, in `.sph/python`, and asks before it changes anything else. Then it
  starts a session of Claude Code that leads you through the rest, from your phone too, to the
  merged pull request: `/sph-adopt`. More in the harness's
  [README](SPHarness/README.md) and on its install page,
  [SPHarness/docs/install.md](SPHarness/docs/install.md).
- **This branch, `main`, is where it is developed**, with itself: the harness is in
  `SPHarness/`, beside this project's settings, pages and stories
  ([AGENTS.md](AGENTS.md)).
