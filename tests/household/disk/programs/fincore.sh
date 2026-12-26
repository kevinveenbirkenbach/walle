#!/usr/bin/env bash
# Param: $@ - a fincore command line that asks for PAGES and FILE; the file named HELD counts as held in memory
set -uo pipefail
while [ "$#" -gt 0 ]; do
  case "$1" in
    --output) shift 2 ;;
    -*) shift ;;
    *) break ;;
  esac
done
status=0
for file in "$@"; do
  if [ ! -r "$file" ]; then
    printf 'fincore: failed to open: %s\n' "$file" >&2
    status=1
    continue
  fi
  pages=0
  [ "${file##*/}" != "$HELD" ] || pages=7
  name="${file//\\/\\x5c}"
  printf '%s %s\n' "$pages" "${name// /\\x20}"
done
exit "$status"
