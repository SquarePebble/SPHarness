#!/bin/bash
# This project's checks, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/verify.sh check            ruff (lint, format) and mypy on SPHarness/ and scripts/,
#                                                   and LICENSE the same as SPHarness/LICENSE
#   bash scripts/project/verify.sh test <paths>     the given paths of this repository's tests, never SPHarness/tests
#   bash scripts/project/verify.sh test-impacted    scripts/tests: few and fast, they always run whole
#   bash scripts/project/verify.sh test-all         the same; no coverage is measured
#
# The harness's own tests, SPHarness/tests, are verify.py's: no verb runs them.
# On the harness's environment, built with: python3 SPHarness/scripts/harness_env.py --setup --lint
# Exit code: 0 passed, 1 failed, 2 could not run.

set -u

python=.sph/venv/bin/python
verb="${1:-}"
case "$verb" in
    check) tools="ruff mypy" ;;
    test | test-impacted | test-all) tools="pytest" ;;
    *)
        echo "Usage: bash scripts/project/verify.sh check | test <paths> | test-impacted | test-all" >&2
        exit 2
        ;;
esac
for tool in $tools; do
    if ! "$python" -m "$tool" --version >/dev/null 2>&1; then
        echo "error: $tool is missing — run: python3 SPHarness/scripts/harness_env.py --setup --lint" >&2
        exit 2
    fi
done

if [ "$verb" != check ]; then
    if [ "$verb" = test ]; then
        shift
        [ "$#" -gt 0 ] || { echo "Usage: bash scripts/project/verify.sh test <paths>" >&2; exit 2; }
        paths=("$@")
        # A path inside SPHarness/, a node id's included: the harness's tests are verify.py's, never this brick's.
        harness=$("$python" - "${paths[@]}" <<'PY'
import os
import sys

root = os.path.realpath("SPHarness")
for raw in sys.argv[1:]:
    path = os.path.realpath(raw.split("::")[0])
    if path == root or path.startswith(root + os.sep):
        print(raw)
PY
)
        if [ -n "$harness" ]; then
            echo "error: the harness's tests are not this brick's: ${harness//$'\n'/ }" >&2
            echo "run them with: python SPHarness/scripts/verify.py --quick <paths>" >&2
            exit 2
        fi
    else
        paths=(scripts/tests)
    fi
    # --ignore: a directory given that holds the harness, `.` included, never runs its tests.
    "$python" -m pytest --ignore=SPHarness "${paths[@]}"
    case "$?" in
        0) exit 0 ;;
        4) exit 2 ;;
    esac
    echo "rerun: bash scripts/project/verify.sh test ${paths[*]}" >&2
    exit 1
fi

rc=0
"$python" -m ruff check SPHarness || rc=1
"$python" -m ruff format --check SPHarness || rc=1
"$python" -m mypy --config-file SPHarness/mypy.ini SPHarness || rc=1
# scripts/ with the harness's settings; their cache directory is outside the repository when given by --config.
"$python" -m ruff check --config SPHarness/ruff.toml --cache-dir .ruff_cache scripts || rc=1
"$python" -m ruff format --check --config SPHarness/ruff.toml --cache-dir .ruff_cache scripts || rc=1
"$python" -m mypy --config-file SPHarness/mypy.ini scripts || rc=1
# The projects receive SPHarness/ alone: its licence is a copy of the repository's.
if ! cmp -s LICENSE SPHarness/LICENSE; then
    echo "error: LICENSE and SPHarness/LICENSE differ — copy LICENSE to SPHarness/LICENSE" >&2
    rc=1
fi
[ "$rc" -eq 0 ] || echo "rerun: bash scripts/project/verify.sh check" >&2
exit "$rc"
