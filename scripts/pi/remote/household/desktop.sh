#!/usr/bin/env bash
# Param: $1 - Incus instance of walle's box
# Param: $2 - Incus project of that instance
# Param: $3 - off: walle has the projector, also after every start of the Pi; on: the desktop of the Pi has it, until off or the next start
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"
WISH="$3"
DESKTOP=display-manager.service
SCREEN=walle-screen.service

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

box() {
  incus exec "$INSTANCE" --project "$PROJECT" -- systemctl "$@" </dev/null
}

[ "$(systemctl show --property=LoadState --value "$DESKTOP")" = loaded ] || fail "this Pi has no desktop, so nothing takes the projector away from walle"

case "$WISH" in
  off)
    systemctl stop "$DESKTOP" || fail "the desktop did not stop and still has the projector"
    systemctl set-default multi-user.target || fail "the desktop is closed, but it comes back with the next start of the Pi"
    box start "$SCREEN" || fail "the desktop is closed, but walle's screen did not start; is it installed in the box?"
    echo "OK: walle has the projector, also after every start of the Pi"
    ;;
  on)
    box stop "$SCREEN" || ! box is-active --quiet "$SCREEN" || fail "walle's screen did not stop and still has the projector"
    if ! systemctl start "$DESKTOP" || ! systemctl is-active --quiet "$DESKTOP"; then
      box start "$SCREEN"
      fail "the desktop did not start, so walle has the projector again"
    fi
    echo "OK: the desktop has the projector until make desktop-off or the next start of the Pi"
    ;;
  *) fail "write on or off, not '$WISH'" ;;
esac
