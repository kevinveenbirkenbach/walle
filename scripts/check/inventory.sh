#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

home=()
if [ -d "$INVENTORY_DIR/home" ]; then
  home=(--home-host "${HOME_HOST:?copy the HOME_ lines of inventory/config.env.example into config.env}")
  [ ! -f "$INVENTORY_DIR/home/lan.yml" ] || home+=(--home-lan "$INVENTORY_DIR/home/lan.yml")
fi
"$PYTHON_BIN" "$WALLE_ROOT/scripts/check/check_inventory.py" --access "$WALLE_ROOT/access.yml" \
  --pi "$CHECK_PI_VARS" --instance "$CHECK_INSTANCE_VARS" --instance-host "$INSTANCE_HOST" "${home[@]}" </dev/null
