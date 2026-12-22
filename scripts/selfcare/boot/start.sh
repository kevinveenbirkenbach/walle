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
  rest=0
  while :; do
    if [ "$rest" -gt 0 ]; then
      rest=$((rest - 1))
      sleep 5
    elif dbclient -T -I 30 -i "$DIR/key" -p "$PORT" "$TARGET" locked; then
      rest=60
    else
      rest=4
    fi
  done
) </dev/null >/dev/null 2>&1 &
echo $! >/run/walle-locked.pid
