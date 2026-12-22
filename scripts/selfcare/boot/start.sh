#!/bin/sh
# Param: $1 - prereqs when initramfs-tools asks for the order
set -u
if [ "${1:-}" = prereqs ]; then
  echo dropbear
  exit 0
fi
DIR=/etc/walle-locked
SECONDS_TO_SEND=30
[ -s "$DIR/target.env" ] || exit 0
# shellcheck source=/dev/null
. "$DIR/target.env"
export HOME="$DIR"

# Exception: with a host key it does not know, dbclient asks without end and keeps one core busy, so it gets a time limit
leave_sign() {
  dbclient -T -I 30 -i "$DIR/key" -p "$PORT" "$TARGET" locked &
  client=$!
  left=$SECONDS_TO_SEND
  while [ "$left" -gt 0 ] && kill -0 "$client"; do
    left=$((left - 1))
    sleep 1
  done
  kill -9 "$client"
  wait "$client"
}

(
  client=""
  trap '[ -z "$client" ] || kill -9 "$client"; exit 0' TERM
  while :; do
    if leave_sign; then rest=60; else rest=4; fi
    while [ "$rest" -gt 0 ]; do
      rest=$((rest - 1))
      sleep 5
    done
  done
) </dev/null >/dev/null 2>&1 &
echo $! >/run/walle-locked.pid
