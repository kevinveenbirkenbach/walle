#!/usr/bin/env bash
# Param: $1... - what the watcher asks Incus: exec INSTANCE --project PROJECT -T -- and a command
set -uo pipefail
shift 6
case "$1" in docker | sh) exec "$@" ;; esac
exec bash /walle/tests/pi/grow/guard/sign_stub.sh "$@"
