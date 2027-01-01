#!/bin/bash
# This project's dry run of its release step, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/release_dry_run.sh <version>    says, in one line, that the release step will first run all
#                                                        the tests on this machine, then try this harness on the
#                                                        projects of the trial's list, and how many
#
# It changes nothing, and runs no test and no project. The work is scripts/release_trial.py's, on the harness's environment: it
# reads the list as the trial does, so that a list the trial would refuse refuses the dry run too.
# Exit code: 0 the release step will run; 1 it would refuse (no project in the list, a list refused); 2 no version
# given, or the harness's environment missing.

set -eu

python=.sph/venv/bin/python
if [ -z "${1:-}" ]; then
    echo "Usage: bash scripts/project/release_dry_run.sh <version>" >&2
    exit 2
fi
if [ ! -x "$python" ]; then
    echo "error: $python is missing — run: python3 SPHarness/scripts/harness_env.py --setup --lint" >&2
    exit 2
fi
# The checks that the step runs before the tests (scripts/project/verify.sh check).
for tool in ruff mypy; do
    if ! "$python" -m "$tool" --version >/dev/null 2>&1; then
        echo "error: $tool is missing — run: python3 SPHarness/scripts/harness_env.py --setup --lint" >&2
        exit 2
    fi
done
# -E -s: the PYTHON* variables of the terminal and the packages of the home directory stay out of it.
exec "$python" -E -s scripts/release_trial.py dry-run
