#!/usr/bin/env bash
# Param: PI - folder that stands for the Pi
# Param: $0 - systemctl, python3 or sync
# Param: $1... - what the scripts ask of it
set -uo pipefail
name="$(basename "$0")"

case "$name $*" in
  "sync ") [ ! -d "$PI/usr/local/lib/walle-grow.new" ] || name="sync before" ;;
  "python3 -c "* | "python3 -m compileall "*) exec "$REAL_PYTHON" "$@" ;;
  "systemctl is-active walle-grow.timer")
    if [ -e "$PI/timer" ]; then echo active; else echo inactive && exit 3; fi
    ;;
  "systemctl enable --now "* | "systemctl start walle-grow.timer") touch "$PI/timer" ;;
  "systemctl stop "* | "systemctl disable --now "*) [[ " $* " != *" walle-grow.timer "* ]] || rm -f "$PI/timer" ;;
esac
printf '%s\n' "$name $*" >>"$PI/calls"
[ ! -e "$PI/broken" ] || [[ "$name $*" != *"$(cat "$PI/broken")"* ]]
