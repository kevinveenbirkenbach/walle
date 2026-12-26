#!/usr/bin/env bash
[ -f "$3" ] || { echo "no password file" >&2; exit 1; }
case "$1" in
  encrypt) echo HIDDEN; base64 -w0 ;;
  decrypt) read -r mark; [ "$mark" = HIDDEN ] || exit 1; base64 -d ;;
esac
