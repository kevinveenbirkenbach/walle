#!/usr/bin/env bash
set -uo pipefail
# Param: HOME - home folder of the menu, from the unit
# Param: XDG_RUNTIME_DIR - runtime folder of the unit; stop.sh leaves the file stop in it

export MESA_GL_VERSION_OVERRIDE=3.3
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
menu=/opt/walle-tv-games/es-de/AppRun
quick_seconds=30
quick_ends=3
quick=0

[ -x "$menu" ] || { printf 'FAIL: the menu %s is missing; run install.sh again\n' "$menu" >&2; exit 1; }

while [ ! -e "$XDG_RUNTIME_DIR/stop" ]; do
  began=$SECONDS
  "$menu" --home "$HOME" --force-kiosk --no-update-check --no-splash
  code=$?
  [ "$code" -ne 0 ] || exit 0
  bash "$here/stop.sh" game
  if [ $((SECONDS - began)) -lt "$quick_seconds" ]; then
    quick=$((quick + 1))
  else
    quick=1
  fi
  [ ! -e "$XDG_RUNTIME_DIR/stop" ] || exit 0
  printf 'the menu ended with code %s, start it again\n' "$code" >&2
  if [ "$quick" -ge "$quick_ends" ]; then
    printf 'FAIL: the menu ended %s times within %s seconds each\n' "$quick" "$quick_seconds" >&2
    exit 1
  fi
  sleep 1
  python3 -m tvgames.menu || exit 1
done
