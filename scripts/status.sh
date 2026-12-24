#!/usr/bin/env bash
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
  recap="$(HOST="$host" awk '$0 ~ "^" ENVIRON["HOST"] " +:"' "$log")"
  if [ -z "$recap" ]; then
    recap="still running or ended without a recap, see $log"
  fi
  printf '%s: %s\n' "$host" "$recap"
}

report "$PI_HOST" "$PI_LOG"
report "$INSTANCE_HOST" "$INSTANCE_LOG"
bash "$(dirname "${BASH_SOURCE[0]}")/household/backup/status.sh"
