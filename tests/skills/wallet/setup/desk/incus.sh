#!/usr/bin/env bash
# Env: BOX - folder that stands for the box
set -uo pipefail
if [ "$1" = remote ]; then
  echo 'walle,unix:///tmp/socket'
  exit 0
fi
shift 5
printf '%s\n' "$*" >>"$BOX/log"
case "$1" in
  tar)
    if [ "$4" = -cf ]; then
      tar -C "$BOX/shared" -cf - .
    else
      tar -tf - >"$BOX/files"
    fi
    ;;
  bash) cat >"$BOX/settings.json" ;;
  test | grep) "${@/\/etc\/walle-wallet/$BOX}" ;;
  walle-wallet) [ ! -e "$BOX/refuses-$2" ] ;;
esac
