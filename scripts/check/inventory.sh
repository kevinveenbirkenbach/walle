#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

home_flags
"$PYTHON_BIN" "$WALLE_ROOT/scripts/check/check_inventory.py" --access "$WALLE_ROOT/access.yml" \
  --pi "$CHECK_PI_VARS" --instance "$CHECK_INSTANCE_VARS" --instance-host "$INSTANCE_HOST" "${HOME_FLAGS[@]}" </dev/null
