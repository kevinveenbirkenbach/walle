#!/usr/bin/env bash
set -uo pipefail
case "$*" in
  "-o link show"*) [ -e "$AIR/adapter" ] ;;
  "-o -4 address show"*) cat "$AIR/address" ;;
  "address flush"*) : >"$AIR/address" ;;
  "address replace"*) printf '5: radio inet %s peer %s scope global\n' "$3" "$5" >"$AIR/address" ;;
  *) printf 'ip %s\n' "$*" >>"$AIR/calls" ;;
esac
