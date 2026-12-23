#!/usr/bin/env bash
# Param: STUB_LOG - file every call is appended to, with the name it was called by
# Param: STUB_CHECK - exit code of the inventory check, which is called as python
echo "$(basename "$0") $*" >>"$STUB_LOG"
[ "$(basename "$0")" != python ] || exit "$STUB_CHECK"
exit 1
