#!/usr/bin/env bash
# Param: PYTHON_BIN  see config.sh; runs the unit tests under tests/
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

cd "$WALLE_ROOT"
"$PYTHON_BIN" -m unittest discover -s tests </dev/null
