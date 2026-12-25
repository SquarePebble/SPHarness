#!/bin/bash
# This project's release step, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/release.sh <version>    writes <version> (YYYY.MM.DD.N) into SPHarness/VERSION, then tries
#                                                this harness on every project of the trial's list
#
# The work is scripts/release_trial.py's, on the harness's environment: it reads the list, the key trial_projects of
# .sph/settings.local.json, as scripts/try_harness.py does, runs that trial and prints its report; the version is put
# back unless every project passed. Then release.py commits it, pushes and tags; the tag starts the publication,
# .github/workflows/release.yml. When the trial runs: docs/project/trial-and-release.md.
# Exit code: 0 every project passed, the version written; 1 the release is refused (no project in the list, a list
# refused, the trial failed, could not run or was stopped), the version as it was; 2 no version given, or the harness's
# environment missing, nothing written.

set -eu

python=.sph/venv/bin/python
if [ -z "${1:-}" ]; then
    echo "Usage: bash scripts/project/release.sh <version>" >&2
    exit 2
fi
if [ ! -x "$python" ]; then
    echo "error: $python is missing — run: python3 SPHarness/scripts/harness_env.py --setup" >&2
    exit 2
fi
# exec: a signal sent to the step reaches the script, which passes it to the trial and puts the version back.
exec "$python" scripts/release_trial.py run "$1"
