#!/bin/sh
case "$*" in *python3*)
  cat >/dev/null
  exit "$CODE"
  ;;
esac
[ "$(grep -c x "$SLEPT")" -ge "$WAITS" ]
