#!/usr/bin/env bash
# Param: $1 - Incus instance that may already hold an adapter
# Param: $2 - Incus project of that instance
# Output: one line per adapter; a USB one by the name svc-virt-incus gives it, which stays the same after a boot and in every port
set -uo pipefail
INSTANCE="$1"
PROJECT="$2"

belongs_to_pi() {
  grep -qsixF "$1" /sys/class/net/*/address /sys/class/net/*/phy80211/macaddress
}

adapters() {
  local place="$1" radio name kind mac
  shift
  "$@" find /sys/class/net -maxdepth 1 -name '[a-zA-Z0-9]*' | while read -r radio; do
    name="${radio##*/}"
    [[ "$name" =~ ^[A-Za-z0-9_.-]+$ ]] || continue
    "$@" test -e "$radio/phy80211" </dev/null || continue
    [ "$place" = pi ] || [ ! -e "/sys/class/net/$name" ] || continue
    kind=built-in
    [[ "$("$@" readlink -f "$radio/device" </dev/null)" != */usb[0-9]* ]] || kind=usb
    mac="$("$@" cat "$radio/phy80211/macaddress" </dev/null)"
    [[ "$mac" =~ ^([0-9a-f]{2}:){5}[0-9a-f]{2}$ ]] || continue
    [ "$place" = pi ] || ! belongs_to_pi "$mac" || continue
    [ -z "$("$@" ip route show default dev "$name" </dev/null 2>/dev/null)" ] || kind=uplink
    [ "$kind" != usb ] || name="wlx${mac//:/}"
    printf 'ADAPTER %s %s %s\n' "$name" "$kind" "$place"
  done
}

adapters pi env
if [ "$(incus list "^$INSTANCE\$" --project "$PROJECT" --format csv -c s)" = RUNNING ]; then
  adapters box incus exec "$INSTANCE" --project "$PROJECT" --
else
  echo "the instance $INSTANCE does not run, so its own adapters stay unknown"
fi
