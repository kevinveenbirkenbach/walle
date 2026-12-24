#!/usr/bin/env bash
set -uo pipefail
on="$(walle-screen)" || exit 1
case "$on" in
  face | photos) systemctl is-active --quiet walle-screen-kiosk.service ;;
  *) exit 1 ;;
esac
