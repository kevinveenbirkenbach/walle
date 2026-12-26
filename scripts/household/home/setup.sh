#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

[ -f "$INVENTORY_FILE" ] || fail "$INVENTORY_FILE is missing; set walle up first, as the README describes"
require_trusted_pi

if [ ! -f "$HOME_LIVE/stick.yml" ]; then
  find_stick || exit 1
  say "OK: next: make deploy-home, it builds the box for Home Assistant; then run make setup-home again"
  exit 0
fi
recap_green "$HOME_LOG" "$HOME_HOST" || fail "the box $HOME_HOST is not deployed yet; run make deploy-home first"
incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
open_incus_tunnel
with_hub home
