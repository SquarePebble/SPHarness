#!/bin/bash
# This project's checks, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/verify.sh check            ruff (lint, format) and mypy on SPHarness/ and scripts/,
#                                                   and LICENSE the same as SPHarness/LICENSE
#   bash scripts/project/verify.sh test <paths>     the given paths of this repository's tests, never SPHarness/tests
#   bash scripts/project/verify.sh test-impacted    scripts/tests, when the change set touches scripts/ or SPHarness/,
#                                                   but for a page of SPHarness/docs/ that these tests do not read
#   bash scripts/project/verify.sh test-all         scripts/tests; no coverage is measured
#
# The harness's own tests, SPHarness/tests, are verify.py's: no verb runs them. Those of scripts/ use the whole
# harness, so a change of either may break them. Of its pages they read one, named below.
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
        # A path inside SPHarness/, a node id's included: the harness's tests are verify.py's, never this brick's. A
        # path that does not exist is a wrong call too: pytest would say so with the code it also gives a broken
        # conftest, which is a failure.
        refused=$("$python" - "${paths[@]}" <<'PY'
import os
import sys

root = os.path.realpath("SPHarness")
for raw in sys.argv[1:]:
    path = os.path.realpath(raw.split("::")[0])
    if path == root or path.startswith(root + os.sep):
        print(f"harness {raw}")
    elif not os.path.exists(path):
        print(f"missing {raw}")
PY
)
        harness=$(sed -n 's/^harness //p' <<<"$refused")
        missing=$(sed -n 's/^missing //p' <<<"$refused")
        if [ -n "$harness" ]; then
            echo "error: the harness's tests are not this brick's: ${harness//$'\n'/ }" >&2
            echo "run them with: python SPHarness/scripts/verify.py --quick <paths>" >&2
            exit 2
        fi
        if [ -n "$missing" ]; then
            echo "error: no such test path: ${missing//$'\n'/ }" >&2
            exit 2
        fi
    else
        # Both variables or neither (SPHarness/docs/project-scripts.md); neither: everything counts as changed.
        if [ "$verb" = test-impacted ] && [ -n "${SPH_CHANGED_FILES:-}" ]; then
            touched=$(grep -E '^(scripts|SPHarness)/' "$SPH_CHANGED_FILES")
            if [ -z "$touched" ]; then
                echo "no test of scripts/tests to run: the change set touches neither scripts/ nor SPHarness/"
                exit 0
            fi
            # The pages that scripts/tests reads, a line each: the others under SPHarness/docs/ change none of its
            # tests. Nothing checks this list here; CI runs all of scripts/tests on every pull request.
            read_pages="SPHarness/docs/rules.md"
            if ! grep -qv '^SPHarness/docs/' <<<"$touched" && ! grep -qxF "$read_pages" <<<"$touched"; then
                echo "no test of scripts/tests to run: of scripts/ and SPHarness/, the change set touches only pages they do not read"
                exit 0
            fi
        fi
        paths=(scripts/tests)
    fi
    # --ignore: a directory given that holds the harness, `.` included, never runs its tests. Whatever pytest's own
    # code (a module or a conftest it cannot import has its own), a failure is 1.
    "$python" -m pytest --ignore=SPHarness -n auto "${paths[@]}" && exit 0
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
