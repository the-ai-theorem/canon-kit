#!/usr/bin/env bash
# Run the canon-kit test suite (stdlib unittest; no third-party deps).
#
#   test/run.sh                 # run everything, verbose
#   test/run.sh test_release    # run one feature module
#   SKIP_SHELL_TESTS=1 test/run.sh   # skip the slower install.sh integration test
set -euo pipefail

root="$(cd "$(dirname "$0")/.." && pwd)"
cd "$root"

py="${PYTHON:-python3}"

if [ "$#" -gt 0 ]; then
  # run named module(s): test/run.sh test_release  ->  python -m unittest test.test_release
  mods=()
  for m in "$@"; do mods+=("test.${m#test.}"); done
  exec "$py" -m unittest -v "${mods[@]}"
fi

exec "$py" -m unittest discover -s test -t . -v
