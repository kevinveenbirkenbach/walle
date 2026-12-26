#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that holds the checked commit
set -eu
for lock in "$1"/.git/*.lock "$2"/*.lock "$2"/refs/heads/*.lock; do
  [ ! -e "$lock" ] || printf '%s\n' "$lock"
done
