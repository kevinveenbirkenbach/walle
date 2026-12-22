#!/usr/bin/env bash
# Param: $@ - arguments of rsync, which runs at RSYNC_KBPS kilobytes per second
set -uo pipefail
exec "$REAL_RSYNC" --bwlimit="$RSYNC_KBPS" "$@"
