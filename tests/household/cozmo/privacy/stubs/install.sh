#!/usr/bin/env bash
words=()
owner=""
for word; do
  case "$word" in
    -o | -g) owner=next ;;
    *)
      [ -n "$owner" ] || words+=("$word")
      owner=""
      ;;
  esac
done
exec /usr/bin/install "${words[@]}"
