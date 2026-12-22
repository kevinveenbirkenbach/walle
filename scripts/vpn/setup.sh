#!/usr/bin/env bash
# Param: $1 - path of the WireGuard file the VPN provider made for you
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"
# shellcheck source-path=SCRIPTDIR source=../setup/wizard.sh
. "$(dirname "${BASH_SOURCE[0]}")/../setup/wizard.sh"
# shellcheck source-path=SCRIPTDIR source=lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

destroy_file() {
  local target
  target="$(realpath -e -- "$file")" || fail "$file is gone already"
  shred -u -- "$target" || fail "$target could not be destroyed; delete it yourself"
  [ ! -L "$file" ] || rm -f -- "$file"
  [ ! -e "$target" ] || fail "$target is still there; delete it yourself"
  tell "OK: $target is destroyed." \
    "Did it come in a .zip, or is a copy in the trash? Delete those too: they hold the same keys."
}

require_core_passage
require_pi_vars
wizard_require
command -v shred >/dev/null || fail "shred is not installed; install the package coreutils"
settings=(--access="$VPN_ACCESS" --pi="$VPN_PI_VARS" --instance="$INSTANCE_HOST" --host="$PI_HOST"
  --inventory="$INVENTORY_FILE" --core-services="$INFINITO_DIR/roles/svc-virt-incus/meta/services.yml")
vpn_inventory ready "${settings[@]}" || exit 1
file="${1:-}"
[ -n "$file" ] || fail "FILE is missing; run make setup-vpn FILE=<path of the file you downloaded>"
case "$file" in
  \~/*) file="$HOME/${file#\~/}" ;;
esac

step "1 of 4: read the file"
vpn_inventory inspect --file="$file" || exit 1

step "2 of 4: the devices at home"
tell "With the VPN on, walle still reaches these devices at home, and no other:"
vpn_inventory devices --access="$VPN_ACCESS" --pi="$VPN_PI_VARS" --instance="$INSTANCE_HOST" || exit 1
if confirm "Is a device missing?"; then
  fail "nothing was written; docs/guide/vpn.md shows how to add a device, then run this command again"
fi

step "3 of 4: write the inventory"
vpn_inventory store --file="$file" "${settings[@]}" \
  --vault-bin="$ANSIBLE_VAULT_BIN" --vault-password-file="$VAULT_PASSWORD_FILE" || exit 1

step "4 of 4: the downloaded file"
tell "$file holds your keys in plain text, and nothing needs it any more."
if confirm "Destroy it now?"; then
  destroy_file
else
  tell "Kept. Only you can read it; delete it once the VPN works."
fi

tell "" "Nothing has changed on the Pi yet. Install the VPN with:" "" "  make deploy-pi" "" \
  "Then prove it with: make vpn-check"
