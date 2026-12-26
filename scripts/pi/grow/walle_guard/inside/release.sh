#!/bin/sh
# Param: $1 - clone the loader of Hermes keeps
# Param: $2 - repository inside it that held the checked commit
# Param: $3... - locks that a killed git left behind; they go
set -eu
clone="$1"
held="$2"
shift 2
rm -f -- "$@"
if git config --file "$clone/.git/config" --get "url.$held.insteadOf" >/dev/null; then
  git config --file "$clone/.git/config" --remove-section "url.$held"
fi
rm -rf "$held"
