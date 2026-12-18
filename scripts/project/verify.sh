#!/bin/bash
# This project's checks, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/verify.sh check            ruff (lint, format) and mypy on SPHarness/ and scripts/
#   bash scripts/project/verify.sh test <paths>     pytest on those paths, SPHarness/tests left out: verify.py runs them
#   bash scripts/project/verify.sh test-impacted    scripts/tests/ when the change set touches scripts/ or SPHarness/
#   bash scripts/project/verify.sh test-all         scripts/tests/
#
# On the harness's environment, built with: python3 SPHarness/scripts/harness_env.py --setup --lint
# The tests of scripts/ use the harness, so a change of either may break them.
# Exit code: 0 passed, 1 failed, 2 could not run.

set -u

python=.sph/venv/bin/python
tests=scripts/tests

pytest() {
    if [ ! -x "$python" ]; then
        echo "error: $python is missing — run: python3 SPHarness/scripts/harness_env.py --setup" >&2
        exit 2
    fi
    # Whatever pytest's own code (a module or a conftest it cannot import has its own), a failure is 1: 2 is for a
    # missing tool or a wrong call.
    "$python" -m pytest -c "$tests/pytest.ini" --rootdir=. --ignore=SPHarness -n auto "$@" && exit 0
    echo "rerun: python SPHarness/scripts/verify.py --quick <the failing node ids>" >&2
    exit 1
}

case "${1:-}" in
    check) ;;
    test)
        shift
        [ "$#" -gt 0 ] || { echo "Usage: bash scripts/project/verify.sh test <paths>" >&2; exit 2; }
        pytest "$@"
        ;;
    test-impacted)
        # Both variables or neither (SPHarness/docs/project-scripts.md); neither: everything counts as changed.
        if [ -n "${SPH_CHANGED_FILES:-}" ] && ! grep -qE '^(scripts|SPHarness)/' "$SPH_CHANGED_FILES"; then
            echo "no test of $tests to run: the change set touches neither scripts/ nor SPHarness/"
            exit 0
        fi
        pytest "$tests"
        ;;
    test-all) pytest "$tests" ;;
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
# scripts/ is this repository's code, held to the harness's settings.
"$python" -m ruff check --config SPHarness/ruff.toml scripts || rc=1
"$python" -m ruff format --check --config SPHarness/ruff.toml scripts || rc=1
"$python" -m mypy --config-file SPHarness/mypy.ini scripts || rc=1
[ "$rc" -eq 0 ] || echo "rerun: bash scripts/project/verify.sh check" >&2
exit "$rc"
