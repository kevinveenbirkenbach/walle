#!/usr/bin/env bash
# Param: $1... - what the scripts of the Pi ask systemd; the timer runs while its mark is there
set -uo pipefail
mark=/run/walle-grow.timer

case "$*" in
  "is-active walle-grow.timer") if [ -e "$mark" ]; then echo active; else echo inactive; fi ;;
  "stop walle-grow.timer walle-grow.service" | "disable --now walle-grow.timer") rm -f "$mark" ;;
  "stop walle-grow.service") ! pgrep -f 'walle_guard look' >/dev/null || pkill -f 'walle_guard look' ;;
  "enable --now walle-grow.timer") touch "$mark" ;;
  daemon-reload) ;;
  *) exit 64 ;;
esac
