#!/usr/bin/env bash
set -uo pipefail
printf '%s\n' "$*" >>"$INCUS_SAW/words"
case "$*" in
  "remote list"*) echo "walle,ssh" ;;
  *"tar -C"*) tar -tf - >"$INCUS_SAW/files" ;;
  *install.sh) cat >"$INCUS_SAW/lines" ;;
  *"bash -s") cat >"$INCUS_SAW/removal" ;;
esac
