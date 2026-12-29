#!/usr/bin/env bash
# Param: $1 - program as the table names it, off since it wanted too much memory three times in one hour
set -uo pipefail
PROGRAM="${1:?usage: start.sh <program>}"
DIR=/run/walle-memory
OFF="$DIR/off/$PROGRAM"

if [ ! -s "$OFF" ]; then
  printf 'FAIL: %s was not switched off because of its memory, so there is nothing to start again\n' "$PROGRAM" >&2
  exit 1
fi
mapfile -t units <"$OFF"
mv "$OFF" "$OFF.next" || exit 1
for mark in "$DIR"/shut/*; do
  if [ -e "$mark" ] && [ "$(<"$mark")" = "$PROGRAM" ]; then rm -f "$mark"; fi
done
if ! systemctl start "${units[@]}"; then
  cat "$OFF.next" >>"$OFF"
  rm -f "$OFF.next"
  exit 1
fi
rm -f "$OFF.next"
