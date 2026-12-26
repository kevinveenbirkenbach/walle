#!/usr/bin/env bash
# Param: $1 - serial number of the leading stick, empty when it has none
set -uo pipefail

SERIAL="${1-}"
LINK=/dev/zigbee

serial_of() {
  local folder
  folder="$(readlink -f "/sys/class/tty/${1##*/}/device")" || return 0
  while [ "$folder" != / ]; do
    if [ -r "$folder/idVendor" ]; then
      cat "$folder/serial" 2>/dev/null
      return 0
    fi
    folder="$(dirname "$folder")"
  done
}

for node in /dev/ttyUSB* /dev/ttyACM*; do
  [ -c "$node" ] || continue
  if [ -z "$SERIAL" ] || [ "$(serial_of "$node")" = "$SERIAL" ]; then
    [ "$(readlink "$LINK")" = "$node" ] || ln -sfn "$node" "$LINK"
    exit 0
  fi
done
rm -f "$LINK"
