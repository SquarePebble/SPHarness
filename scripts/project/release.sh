#!/bin/bash
# This project's release step, for the harness (SPHarness/docs/project-scripts.md):
#
#   bash scripts/project/release.sh <version>    writes <version> (YYYY.MM.DD.N) into SPHarness/VERSION
#
# Nothing else: release.py commits it, pushes and tags; the tag starts the publication,
# .github/workflows/release.yml. Exit code: 0 written, 2 no version given.

set -eu

if [ -z "${1:-}" ]; then
    echo "Usage: bash scripts/project/release.sh <version>" >&2
    exit 2
fi
printf '%s\n' "$1" >SPHarness/VERSION
