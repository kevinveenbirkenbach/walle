#!/usr/bin/env bash
# Param: $1... - what the watcher asks Incus: exec INSTANCE --project PROJECT -T -- and a command
set -uo pipefail
shift 6
[ "$1" != docker ] || exec "$@"
exec bash /walle/tests/pi/grow/guard/sign_stub.sh "$@"
