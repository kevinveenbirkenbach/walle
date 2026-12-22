#!/usr/bin/env bash
# Param: $1 - container of Hermes
# Param: $2 - chat that gets the text of the standard input as a small file, as platform:id
set -uo pipefail

[ "$#" -eq 2 ] || {
  printf 'FAIL: usage: attach.sh <container> <platform:id>\n' >&2
  exit 1
}
# Exception: Hermes puts the text of a message into the history the model reads, but of a file it only notes that there was one.
# shellcheck disable=SC2016
exec docker exec -i --user hermes "$1" sh -c '
  umask 077
  folder="$(mktemp -d)" || exit 1
  trap "rm -rf \"$folder\"" EXIT
  cat >"$folder/day.txt" || exit 1
  hermes send --quiet --to "$1" "MEDIA:$folder/day.txt"
' sh "$2"
