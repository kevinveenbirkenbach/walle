#!/usr/bin/env bash
set -uo pipefail
for device in /sys/bus/usb/devices/*; do
  vendor="$(cat "$device/idVendor" 2>/dev/null)" || continue
  product="$(cat "$device/idProduct" 2>/dev/null)" || continue
  port="${device##*/}"
  name="$(cat "$device/manufacturer" "$device/product" 2>/dev/null | tr '\t\n' '  ')"
  printf 'device\t%s\t%s:%s\t%s\n' "$port" "$vendor" "$product" "$name"
  find "$device:"*/ -path '*/capabilities/key' 2>/dev/null | while read -r keys; do
    printf 'keys\t%s\t%s\n' "$port" "$(cat "$keys" 2>/dev/null)"
  done
done
printf 'end\n'
