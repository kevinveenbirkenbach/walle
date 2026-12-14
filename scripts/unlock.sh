#!/usr/bin/env bash
# Param: PI_ADDRESS PI_TARGET BOOT_HOST_ALIAS PINNED_KNOWN_HOSTS SYSTEM_KNOWN_HOSTS TRUSTED_BACKUP_KNOWN_HOSTS UNLOCK_COMMAND UNLOCK_TIMEOUT LOG_DIR  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/unlock.log") 2>&1
say "LUKS unlock of $PI_HOST through the initramfs key pinned as $BOOT_HOST_ALIAS"

ssh-keygen -F "$BOOT_HOST_ALIAS" -f "$PINNED_KNOWN_HOSTS" >/dev/null || fail "$BOOT_HOST_ALIAS is not pinned in $PINNED_KNOWN_HOSTS; build the image with lim"

system_up() {
  ssh -n -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS $TRUSTED_BACKUP_KNOWN_HOSTS" "$PI_TARGET" true 2>/dev/null
}

if system_up; then
  say "OK: $PI_ADDRESS already runs the unlocked system with its trusted sshd key; nothing to unlock"
  exit 0
fi

say "type the LUKS passphrase when asked; it is neither echoed nor logged"
ssh -o HostKeyAlias="$BOOT_HOST_ALIAS" -o UserKnownHostsFile="$PINNED_KNOWN_HOSTS" -o StrictHostKeyChecking=yes \
  -t "root@$PI_ADDRESS" "$UNLOCK_COMMAND" </dev/tty >/dev/tty 2>/dev/tty || true

say "waiting up to $UNLOCK_TIMEOUT s for the unlocked system's sshd"
deadline=$((SECONDS + UNLOCK_TIMEOUT))
while [ "$SECONDS" -lt "$deadline" ]; do
  if system_up; then
    say "OK: $PI_HOST booted; its sshd presents the trusted key"
    exit 0
  fi
  sleep 5
done
fail "$PI_HOST did not come up with a trusted sshd key within $UNLOCK_TIMEOUT s; if it runs, check its key with make hostkey-verify, never accept a new one blindly"
