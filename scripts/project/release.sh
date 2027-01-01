#!/bin/bash
# This project's release step, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/release.sh <version>    runs all the tests on this machine (verify.py --full), writes
#                                                <version> (YYYY.MM.DD.N) into SPHarness/VERSION, then tries this
#                                                harness on every project of the trial's list
#
# The work is scripts/release_trial.py's, on the harness's environment, built with --lint: it reads the list, the key
# trial_projects of .sph/settings.local.json, as scripts/try_harness.py does, holds the machine's lock of heavy runs
# for the tests and the trial, for which it waits 15 minutes at most, and prints what they say; the version is written
# once the tests passed, and put back unless every project passed. Then release.py commits it, pushes and tags; the tag
# starts the publication, .github/workflows/release.yml. When the trial runs: docs/project/trial-and-release.md.
# Exit code: 0 every project passed, the version written; 1 the release is refused (no project in the list, a list
# refused, the lock not free in time, the tests or the trial failed, could not run or were stopped), the version as it
# was; 2 no version given, or the harness's environment missing, its two tools included, nothing written.

set -eu

python=.sph/venv/bin/python
if [ -z "${1:-}" ]; then
    echo "Usage: bash scripts/project/release.sh <version>" >&2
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
# exec: a signal sent to the step reaches the script, which passes it to the trial and puts the version back.
# -E -s: the PYTHON* variables of the terminal and the packages of the home directory stay out of it.
exec "$python" -E -s scripts/release_trial.py run "$1"
