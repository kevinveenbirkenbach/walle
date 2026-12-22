#!/bin/sh
set -u
for device in /sys/bus/usb/devices/*; do
  [ -r "$device/idVendor" ] || continue
  port="${device##*/}"
  name="$(cat "$device/manufacturer" "$device/product" 2>/dev/null | tr '\t\n' '  ')"
  printf 'device\t%s\t%s:%s\t%s\n' "$port" "$(cat "$device/idVendor")" "$(cat "$device/idProduct")" "$name"
  find "$device:"*/ -path '*/capabilities/key' 2>/dev/null | while read -r keys; do
    printf 'keys\t%s\t%s\n' "$port" "$(cat "$keys")"
  done
done
printf 'end\n'
