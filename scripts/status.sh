#!/usr/bin/env bash
# Param: PI_HOST PI_LOG INSTANCE_HOST INSTANCE_LOG  see config.sh; prints the PLAY RECAP line of each deploy log
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

report() {
  local host="$1" log="$2" recap
  if [ ! -f "$log" ]; then
    printf '%s: not deployed yet (%s missing)\n' "$host" "$log"
    return 0
  fi
  recap="$(grep -aE "^${host} +:" "$log" || true)"
  printf '%s: %s\n' "$host" "${recap:-still running or ended without a recap, see $log}"
}

report "$PI_HOST" "$PI_LOG"
report "$INSTANCE_HOST" "$INSTANCE_LOG"
