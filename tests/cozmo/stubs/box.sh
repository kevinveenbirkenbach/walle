#!/usr/bin/env bash
set -uo pipefail
case "$*" in
  list*) echo RUNNING ;;
  *" find "*) printf '/sys/class/net/%s\n' lo radio9 ;;
  *" readlink "*) echo /sys/devices/usb1/net ;;
esac
