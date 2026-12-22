#!/usr/bin/env bash
# Param: $1 - Incus instance that may already hold an adapter
# Param: $2 - Incus project of that instance
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"

adapters() {
  local place="$1" radio name kind
  shift
  "$@" find /sys/class/net -maxdepth 1 -name '[a-zA-Z0-9]*' | while read -r radio; do
    name="${radio##*/}"
    [[ "$name" =~ ^[A-Za-z0-9_.-]+$ ]] || continue
    "$@" test -e "$radio/phy80211" </dev/null || continue
    [ "$place" = pi ] || [ ! -e "/sys/class/net/$name" ] || continue
    kind=built-in
    [[ "$("$@" readlink -f "$radio/device" </dev/null)" != */usb[0-9]* ]] || kind=usb
    [ -z "$("$@" ip route show default dev "$name" </dev/null 2>/dev/null)" ] || kind=uplink
    printf 'ADAPTER %s %s %s\n' "$name" "$kind" "$place"
  done
}

adapters pi env
if [ "$(incus list "^$INSTANCE\$" --project "$PROJECT" --format csv -c s)" = RUNNING ]; then
  adapters box incus exec "$INSTANCE" --project "$PROJECT" --
else
  echo "the instance $INSTANCE does not run, so its own adapters stay unknown"
fi
