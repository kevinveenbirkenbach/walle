#!/usr/bin/env bash
# Param: PYTHON_BIN CHECK_PI_VARS CHECK_INSTANCE_VARS INSTANCE_HOST  see config.sh; compares both host_vars files with access.yml, exit 1 on a widening
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

"$PYTHON_BIN" "$WALLE_ROOT/scripts/check/check_inventory.py" --access "$WALLE_ROOT/access.yml" \
  --pi "$CHECK_PI_VARS" --instance "$CHECK_INSTANCE_VARS" --instance-host "$INSTANCE_HOST" </dev/null
