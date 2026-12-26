#!/bin/sh
conf=$(sed -n 's/^Environment=WALLE_SCREEN_CONFIG=//p' "$UNITS"/*.d/states.conf)
state=$(sed -n 's/^SCREEN_STATE_FILE=//p' "$conf")
echo "$state $(cat "$state")" >> "$SEEN"
cksum < "$SETTINGS" >> "$SUMS"
[ -z "${ENDS_WITH-}" ] || [ "$(wc -l < "$SEEN")" -lt 3 ] || kill "-$ENDS_WITH" "$PPID"
