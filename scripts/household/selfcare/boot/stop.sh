#!/bin/sh
# Param: $1 - prereqs when initramfs-tools asks for the order
set -u
if [ "${1:-}" = prereqs ]; then
  echo ""
  exit 0
fi
[ -s /run/walle-locked.pid ] || exit 0
kill "$(cat /run/walle-locked.pid)" 2>/dev/null
rm -f /run/walle-locked.pid
