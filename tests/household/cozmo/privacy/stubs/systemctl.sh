#!/usr/bin/env bash
echo "systemctl $*" >>"$LOG"
case "$1" in
  is-enabled | is-active) exit "$VOICE" ;;
esac
