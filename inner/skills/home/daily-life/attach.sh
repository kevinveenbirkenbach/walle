#!/usr/bin/env bash
# Param: $1 - container of Hermes
# Param: $2 - chat that gets the text of the standard input as a small file, as platform:id
set -uo pipefail

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

inside() {
  docker exec -i --user hermes "$@"
}

[ "$#" -eq 2 ] || fail "usage: attach.sh <container> <platform:id>"
box="$1"
# Exception: Hermes puts the text of a message into the history the model reads, but of a file it only notes that there was one.
folder="$(inside "$box" mktemp -d </dev/null)" || fail "no folder in $box"
trap 'inside "$box" rm -rf "$folder" </dev/null' EXIT
inside "$box" tee "$folder/day.txt" >/dev/null || fail "no file in $box"
inside "$box" hermes send --quiet --to "$2" "MEDIA:$folder/day.txt" </dev/null || fail "the chat did not take the file"
