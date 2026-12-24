#!/bin/sh
# Param: $1 - chat that gets the text of the standard input as a small file, as platform:id
# Param: $2 - seconds the chat has to take it
set -u
umask 077

folder="$(mktemp -d -t walle-note.XXXXXXXX)" || exit 1
find "$(dirname "$folder")" -maxdepth 1 -name 'walle-note.*' -mmin +5 -exec rm -rf {} +
{
  cat >"$folder/walle.txt" && [ -s "$folder/walle.txt" ] \
    && timeout -k 5 "$2" hermes send --quiet --to "$1" "MEDIA:$folder/walle.txt" </dev/null >&2 \
    && echo sent
} | {
  told="$(cat)"
  rm -rf "$folder"
  [ "$told" = sent ]
}
sent=$?
rm -rf "$folder"
exit "$sent"
