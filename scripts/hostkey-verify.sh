#!/usr/bin/env bash
# Param: PI_ADDRESS PI_TARGET SYSTEM_KNOWN_HOSTS TRUSTED_BACKUP_KNOWN_HOSTS LOG_DIR  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/hostkey-verify.log") 2>&1
say "host key check of the system sshd on $PI_ADDRESS (after the LUKS unlock)"

probe() {
  ssh -n -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$1" "$PI_TARGET" true
}

if probe "$SYSTEM_KNOWN_HOSTS"; then
  say "OK: $PI_ADDRESS matches $SYSTEM_KNOWN_HOSTS"
  exit 0
fi

[ -s "$TRUSTED_BACKUP_KNOWN_HOSTS" ] || fail "$TRUSTED_BACKUP_KNOWN_HOSTS is missing; compare the key with the Pi's console (ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub) before trusting it"
backup_entries="$(ssh-keygen -F "$PI_ADDRESS" -f "$TRUSTED_BACKUP_KNOWN_HOSTS" | grep -v '^#' || true)"
[ -n "$backup_entries" ] || fail "no $PI_ADDRESS entry in $TRUSTED_BACKUP_KNOWN_HOSTS"

if ! probe "$TRUSTED_BACKUP_KNOWN_HOSTS"; then
  fail "$PI_ADDRESS does not present the trusted system key. If it still runs the initramfs, run make unlock first; otherwise check the Pi at its console. Do NOT accept a new key."
fi

printf '%s\n' "$backup_entries" >>"$SYSTEM_KNOWN_HOSTS"
probe "$SYSTEM_KNOWN_HOSTS"
say "OK: restored the verified $PI_ADDRESS entries from $TRUSTED_BACKUP_KNOWN_HOSTS into $SYSTEM_KNOWN_HOSTS"
