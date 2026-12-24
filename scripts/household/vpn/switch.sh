#!/usr/bin/env bash
# Param: $1 - on or off
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

case "${1:-}" in
  on)
    require_core_passage
    value=true
    effect="After that walle goes out through the VPN, or not at all."
    ;;
  off)
    value=false
    effect="After that walle goes out under the address of your flat again."
    ;;
  *) fail "usage: switch.sh on|off" ;;
esac
require_pi_vars
[ "$value" = false ] || require_core_on_pi
vpn_inventory switch --pi="$VPN_PI_VARS" --instance="$INSTANCE_HOST" --host="$PI_HOST" --inventory="$INVENTORY_FILE" --value="$value" || exit 1
tell "" "Nothing has changed on the Pi yet. Make it real with:" "" "  make deploy-pi" "" "$effect"
