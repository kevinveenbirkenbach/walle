#!/usr/bin/env bash
set -uo pipefail

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || fail "cannot find the folder of ${BASH_SOURCE[0]}"
tries=30

until docker exec hermes true </dev/null >/dev/null 2>&1; do
  tries=$((tries - 1))
  [ "$tries" -gt 0 ] || fail "the container hermes does not answer, so the old questions of the room stay"
  sleep 10
done
docker exec -i -u hermes hermes python3 -I - /opt/data <"$here/forget.py" || fail "old questions of the room may still be there; read the lines above"
