#!/usr/bin/env bash
# Param: BOX - folder that stands for walle's box
# Param: $1... - what the watcher asks Hermes
set -uo pipefail
job="$BOX/job"

case "$1 $2" in
  "send --quiet")
    [ ! -e "$BOX/silent" ] || exit 1
    printf '%s\0' "$4" "$6" >>"$BOX/messages"
    ;;
  "cron list")
    [ ! -e "$BOX/no-list" ] || exit 1
    [ ! -e "$BOX/other-job" ] || cat "$BOX/other-job"
    [ ! -e "$job" ] || [ "$3 $(cat "$job")" = " off" ] || echo "    Name:      skill-grow"
    ;;
  "cron resume") [ -e "$job" ] && echo on >"$job" ;;
  "cron create") printf '%s\n' "$@" >"$BOX/job-words" && echo on >"$job" ;;
  "cron pause") [ -e "$job" ] && echo off >"$job" ;;
  *) exit 64 ;;
esac
