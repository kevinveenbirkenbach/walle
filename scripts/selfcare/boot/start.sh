#!/bin/sh
# Param: $1 - prereqs when initramfs-tools asks for the order
set -u
if [ "${1:-}" = prereqs ]; then
  echo dropbear
  exit 0
fi
DIR=/etc/walle-locked
[ -s "$DIR/target.env" ] || exit 0
# shellcheck source=/dev/null
. "$DIR/target.env"
export HOME="$DIR"
(
  while :; do
    if dbclient -T -I 30 -i "$DIR/key" -p "$PORT" "$TARGET" locked; then
      sleep 300
    else
      sleep 20
    fi
  done
) </dev/null >/dev/null 2>&1 &
echo $! >/run/walle-locked.pid
