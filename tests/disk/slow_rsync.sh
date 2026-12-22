#!/usr/bin/env bash
# Param: $@ - arguments of rsync, which runs at RSYNC_KBPS kilobytes per second and ends with RSYNC_STATUS when it worked
set -uo pipefail
trap : INT
"$REAL_RSYNC" --bwlimit="$RSYNC_KBPS" "$@" || exit
exit "$RSYNC_STATUS"
