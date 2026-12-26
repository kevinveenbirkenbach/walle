#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/hostkey-verify.log") 2>&1
say "host key check of the system sshd on $PI_ADDRESS (after the LUKS unlock)"

if ssh_pi true; then
  say "OK: $PI_ADDRESS matches $SYSTEM_KNOWN_HOSTS"
  exit 0
fi

fail "$PI_ADDRESS does not present a key trusted in $SYSTEM_KNOWN_HOSTS. If it still runs the initramfs, run make unlock first. Otherwise compare the key at the Pi's console (ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub) as step 3 of docs/guide/setup.md describes; never accept a changed key without that check."
