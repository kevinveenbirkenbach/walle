#!/usr/bin/env bash
# Param: PLACES - set by the caller: files and folders that change together; the new one of each lies beside it and ends in .next
# Param: STAGE - set by the caller: folder with the copied program, removed at the end
# Param: DONE - the caller sets it to yes after its last step; until then every end brings the old version back
set -uo pipefail
DONE=no
SWAPPED=()
NEW_UNITS=()
OLD_UNITS=()
IDLE_UNITS=()

remember() {
  local unit
  for unit in "$@"; do
    systemctl is-enabled --quiet "$unit" 2>/dev/null || NEW_UNITS+=("$unit")
    if systemctl is-active --quiet "$unit"; then OLD_UNITS+=("$unit"); else IDLE_UNITS+=("$unit"); fi
  done
}

swap() {
  local place
  trap '' HUP INT TERM PIPE
  for place in "${PLACES[@]}"; do
    if [ -e "$place" ]; then
      rm -rf "$place.old" || return 1
      mv "$place" "$place.old" || return 1
    fi
    SWAPPED+=("$place")
    mv "$place.next" "$place" || return 1
  done
  trap - HUP INT TERM PIPE
}

undo() {
  local place status=0
  [ "${#NEW_UNITS[@]}" -eq 0 ] || systemctl disable "${NEW_UNITS[@]}" 2>/dev/null
  [ "${#IDLE_UNITS[@]}" -eq 0 ] || systemctl stop "${IDLE_UNITS[@]}" 2>/dev/null
  for place in "${SWAPPED[@]}"; do
    rm -rf "$place" || status=1
    [ ! -e "$place.old" ] || mv "$place.old" "$place" || status=1
  done
  [ "${#SWAPPED[@]}" -eq 0 ] || systemctl daemon-reload || status=1
  [ "${#OLD_UNITS[@]}" -eq 0 ] || systemctl start "${OLD_UNITS[@]}" || status=1
  [ "$status" -ne 0 ] || echo "== every file and timer is as it was before"
  return "$status"
}

finish() {
  local place
  trap '' HUP INT TERM PIPE
  if [ "$DONE" != yes ] && ! undo; then
    printf 'FAIL: what ran before is not back either; look for files that end in .old beside: %s\n' "${PLACES[*]}"
  else
    for place in "${PLACES[@]}"; do
      rm -rf "$place.next"
      [ ! -e "$place" ] || rm -rf "$place.old"
    done
  fi
  rm -rf "$STAGE"
}
trap finish EXIT
