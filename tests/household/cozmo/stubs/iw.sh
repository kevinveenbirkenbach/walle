#!/usr/bin/env bash
set -uo pipefail
case "$*" in
  *" link") cat "$AIR/link" ;;
  *" scan dump")
    if [ -s "$AIR/looks" ]; then
      head -n 1 "$AIR/looks"
      sed -i 1d "$AIR/looks"
    else
      cat "$AIR/scan"
    fi
    ;;
  *) printf 'iw %s\n' "$*" >>"$AIR/calls" ;;
esac
