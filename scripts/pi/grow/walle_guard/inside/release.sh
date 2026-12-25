#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that held the checked commit
set -eu
rm -f "$1"/.git/*.lock
if git config --file "$1/.git/config" --get "url.$2.insteadOf" >/dev/null; then
  git config --file "$1/.git/config" --remove-section "url.$2"
fi
rm -rf "$2"
