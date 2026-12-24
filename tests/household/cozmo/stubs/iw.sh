#!/usr/bin/env bash
set -uo pipefail
case "$*" in
  *" link") cat "$AIR/link" ;;
  *" scan dump") cat "$AIR/scan" ;;
  *) printf 'iw %s\n' "$*" >>"$AIR/calls" ;;
esac
