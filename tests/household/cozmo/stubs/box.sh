#!/usr/bin/env bash
set -uo pipefail
case "$*" in
  list*) echo RUNNING ;;
  *" find "*) printf '/sys/class/net/%s\n' lo 'x ADAPTER lo usb pi' radio9 ;;
  *" readlink "*) echo /sys/devices/usb1/net ;;
  *" cat "*) echo 00:c0:ca:12:34:56 ;;
esac
