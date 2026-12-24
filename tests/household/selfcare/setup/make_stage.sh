#!/usr/bin/env bash
# Param: $1 - folder scripts/household/selfcare
# Param: $2 - settings of the machine
# Param: $3 - where the stage goes; nothing is there yet
set -uo pipefail

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

# shellcheck source=/dev/null
. "$1/stage.sh"
make_stage "$2"
mv "$STAGE" "$3"
