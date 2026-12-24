#!/usr/bin/env bash
# Param: STUB_LOG - file every call is appended to, with the name it was called by
# Param: STUB_CHECK - exit code of the inventory check, which is called as python
# Param: STUB_REST - exit code of every other call
# Param: INCUS_REMOTE - the name that incus lists
echo "$(basename "$0") $*" >>"$STUB_LOG"
[ "$(basename "$0")" != incus ] || echo "$INCUS_REMOTE,unix"
case "$*" in
  *check_inventory.py*) exit "$STUB_CHECK" ;;
  *) exit "$STUB_REST" ;;
esac
