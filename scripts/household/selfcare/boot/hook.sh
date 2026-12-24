#!/bin/sh
# Param: $1 - prereqs when initramfs-tools asks for the order
set -u
if [ "${1:-}" = prereqs ]; then
  echo ""
  exit 0
fi
# shellcheck source=/dev/null
. /usr/share/initramfs-tools/hook-functions
FROM=/etc/walle-selfcare/locked
TO="$DESTDIR/etc/walle-locked"
[ -s "$FROM/key" ] || exit 0
copy_exec /usr/bin/dbclient /bin
mkdir -p "$TO/.ssh"
cp "$FROM/key" "$FROM/target.env" "$TO/"
cp "$FROM/known_hosts" "$TO/.ssh/known_hosts"
chmod 0700 "$TO" "$TO/.ssh"
chmod 0600 "$TO/key" "$TO/.ssh/known_hosts"
