#!/usr/bin/env bash
# Param: STAGE - set by make_stage, folder with everything one machine gets; removed on exit
# Param: SELFCARE_DIR - folder of this file
set -uo pipefail
SELFCARE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

make_stage() {
  STAGE="$(mktemp -d)" || fail "could not make a folder for the files"
  trap 'rm -rf "$STAGE"' EXIT
  cp -R "$SELFCARE_DIR/walle_selfcare" "$SELFCARE_DIR/units" "$SELFCARE_DIR/swap.sh" "$STAGE/" || fail "could not copy $SELFCARE_DIR"
  find "$STAGE" -type d -name __pycache__ -prune -exec rm -rf {} +
  cp "$1" "$STAGE/" || fail "could not copy $1"
}

ask_token() {
  local token
  printf 'Paste the access token of the chat account that writes the messages. You will not see it.\n' >/dev/tty
  read -rsp "Token (empty keeps the one on $1): " token </dev/tty || fail "no terminal to ask for the token"
  printf '\n' >/dev/tty
  if [ -n "$token" ]; then
    printf '%s\n' "$token" >"$STAGE/token" || fail "could not keep the token for the copy"
  fi
}

on_pi() {
  local said
  said="$(ansible_pi -m "$1" -a "$2")" || fail "$3: $said"
}
