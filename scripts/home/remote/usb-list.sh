#!/usr/bin/env bash
set -uo pipefail

SYSFS=/sys/bus/usb/devices
[ -d "$SYSFS" ] || { echo "FAIL: $SYSFS is missing on this machine" >&2; exit 1; }

value() {
  if [ -r "$1" ]; then
    tr -d '\t\n' <"$1"
  fi
}

for device in "$SYSFS"/*; do
  [ -r "$device/idVendor" ] || continue
  ports="$(find "$device"/*:*/ttyUSB* "$device"/*:*/tty/ttyACM* -maxdepth 0 -printf '%f\n' 2>/dev/null | sort -u | paste -sd, -)"
  printf '%s\t%s:%s\t%s\t%s\t%s\t%s\n' "$(basename "$device")" "$(value "$device/idVendor")" \
    "$(value "$device/idProduct")" "$(value "$device/manufacturer")" "$(value "$device/product")" \
    "$(value "$device/serial")" "$ports"
done
