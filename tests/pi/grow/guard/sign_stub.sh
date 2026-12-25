#!/usr/bin/env bash
# Param: BOX - folder that keeps the sign of a deploy
# Param: $1... - what the watcher asks systemd in the box
set -uo pipefail

case "$1 $2" in
  "systemctl show")
    if [ -e "$BOX/sign" ]; then
      printf 'ActiveState=active\nDescription=%s\n' "$(cat "$BOX/sign")"
    else
      printf 'ActiveState=inactive\nDescription=walle-deploy.service\n'
    fi
    ;;
  "systemctl stop") rm "$BOX/sign" ;;
  "systemd-run --quiet")
    [ ! -e "$BOX/sign" ] || exit 1
    [[ " $* " == *" --property=RuntimeMaxSec="* ]] || exit 64
    for word in "$@"; do
      case "$word" in --description=*) printf '%s\n' "${word#*=}" >"$BOX/sign" ;; esac
    done
    cat "$BOX/sign" >>"$BOX/signs"
    ;;
  *) exit 64 ;;
esac
