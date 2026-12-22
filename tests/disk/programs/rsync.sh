#!/usr/bin/env bash
# Param: $@ - arguments of rsync, which runs at RSYNC_KBPS kilobytes per second and, when it worked, ends with RSYNC_STATUS or, for a comparison, COMPARE_STATUS
set -uo pipefail
trap : INT
"$REAL_RSYNC" --stats --bwlimit="$RSYNC_KBPS" "$@" || exit
case " $* " in
  *" --dry-run "*) exit "$COMPARE_STATUS" ;;
esac
exit "$RSYNC_STATUS"
