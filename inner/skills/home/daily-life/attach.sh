#!/usr/bin/env bash
# Param: $1 - container of Hermes
# Param: $2 - chat that gets the text of the standard input as a small file, as platform:id
set -uo pipefail
# Param: PATIENCE - seconds the chat has to take the file; less than the program that starts this script waits for it
PATIENCE=60

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[ "$#" -eq 2 ] || fail "usage: attach.sh <container> <platform:id>"
post="$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/post.sh"
steps="$(cat "$post")" || fail "cannot read $post"
docker exec -i --user hermes "$1" sh -c "$steps" sh "$2" "$PATIENCE" || fail "the chat did not take the file"
