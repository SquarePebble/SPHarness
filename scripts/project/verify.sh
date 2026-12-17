#!/bin/bash
# This project's checks, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/verify.sh check            ruff (lint, format) and mypy on SPHarness/
#   bash scripts/project/verify.sh test <paths>     nothing: the tests are the harness's own
#   bash scripts/project/verify.sh test-impacted    nothing: verify.py runs the harness's tests
#   bash scripts/project/verify.sh test-all         nothing: the same
#
# On the harness's environment, built with: python3 SPHarness/scripts/harness_env.py --setup --lint
# Exit code: 0 passed, 1 failed, 2 could not run.

set -u

python=.sph/venv/bin/python
case "${1:-}" in
    check) ;;
    test | test-impacted | test-all) exit 0 ;;
    *)
        echo "Usage: bash scripts/project/verify.sh check | test <paths> | test-impacted | test-all" >&2
        exit 2
        ;;
esac
for tool in ruff mypy; do
    if ! "$python" -m "$tool" --version >/dev/null 2>&1; then
        echo "error: $tool is missing — run: python3 SPHarness/scripts/harness_env.py --setup --lint" >&2
        exit 2
    fi
done
rc=0
"$python" -m ruff check SPHarness || rc=1
"$python" -m ruff format --check SPHarness || rc=1
"$python" -m mypy --config-file SPHarness/mypy.ini SPHarness || rc=1
[ "$rc" -eq 0 ] || echo "rerun: bash scripts/project/verify.sh check" >&2
exit "$rc"
