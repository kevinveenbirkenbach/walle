#!/usr/bin/env bash
# Param: PI_HOST PI_ADDRESS PI_TARGET BOOT_HOST_ALIAS PINNED_KNOWN_HOSTS SYSTEM_KNOWN_HOSTS UNLOCK_COMMAND UNLOCK_TIMEOUT LOG_DIR  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

mkdir -p "$LOG_DIR"
exec > >(tee -a "$LOG_DIR/unlock.log") 2>&1
say "LUKS unlock of $PI_HOST through the initramfs key pinned as $BOOT_HOST_ALIAS"

ssh-keygen -F "$BOOT_HOST_ALIAS" -f "$PINNED_KNOWN_HOSTS" >/dev/null || fail "$BOOT_HOST_ALIAS is not pinned in $PINNED_KNOWN_HOSTS; build the image with lim --type guided as README step 2 describes"

system_up() {
  ssh -n -o BatchMode=yes -o ConnectTimeout=5 -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$SYSTEM_KNOWN_HOSTS" "$PI_TARGET" true 2>/dev/null
}

system_fingerprint() {
  local scanned fingerprint boot
  scanned="$(ssh-keyscan -T 5 -t ed25519 "$PI_ADDRESS" 2>/dev/null || true)"
  [ -n "$scanned" ] || return 1
  fingerprint="$(ssh-keygen -lf - <<<"$scanned" | awk 'NR==1{print $2}')"
  [ -n "$fingerprint" ] || return 1
  boot="$(ssh-keygen -l -F "$BOOT_HOST_ALIAS" -f "$PINNED_KNOWN_HOSTS")"
  if grep -qF " $fingerprint" <<<"$boot"; then
    return 1
  fi
  printf '%s\n' "$fingerprint"
}

report_untrusted() {
  local fingerprint="$1" until="$2" known
  known="$(ssh-keygen -l -F "$PI_ADDRESS" -f "$SYSTEM_KNOWN_HOSTS" 2>/dev/null || true)"
  if grep -qF " $fingerprint" <<<"$known"; then
    while :; do
      sleep 5
      if system_up; then
        say "OK: $PI_HOST booted; its sshd presents the trusted key"
        exit 0
      fi
      [ "$SECONDS" -lt "$until" ] || break
    done
    fail "$PI_ADDRESS presents its trusted key but refuses the login of $PI_TARGET until the $UNLOCK_TIMEOUT s timeout; check the login username and SSH public key you gave lim in README step 2.2"
  fi
  if [ -n "$known" ]; then
    fail "$PI_ADDRESS presents $fingerprint, not the key trusted in $SYSTEM_KNOWN_HOSTS; stop and check at the Pi's console as README step 3.2 describes, never replace the key blindly"
  fi
  say "OK: the disk of $PI_HOST is unlocked and its system runs, but its sshd key is new and not trusted yet"
  say "new key: $fingerprint (ED25519); compare it at the Pi's console as README step 3.2 describes before you trust it"
  exit 0
}

if system_up; then
  say "OK: $PI_ADDRESS already runs the unlocked system with its trusted sshd key; nothing to unlock"
  exit 0
fi
if fingerprint="$(system_fingerprint)"; then
  report_untrusted "$fingerprint" "$((SECONDS + UNLOCK_TIMEOUT))"
fi

say "type the LUKS passphrase when asked; it is neither echoed nor logged"
ssh -o HostName="$PI_ADDRESS" -o User=root -o HostKeyAlias="$BOOT_HOST_ALIAS" \
  -o UserKnownHostsFile="$PINNED_KNOWN_HOSTS" -o StrictHostKeyChecking=yes \
  -t "$BOOT_HOST_ALIAS" "$UNLOCK_COMMAND" </dev/tty >/dev/tty 2>/dev/tty || true

say "waiting up to $UNLOCK_TIMEOUT s for the unlocked system's sshd"
deadline=$((SECONDS + UNLOCK_TIMEOUT))
while [ "$SECONDS" -lt "$deadline" ]; do
  if system_up; then
    say "OK: $PI_HOST booted; its sshd presents the trusted key"
    exit 0
  fi
  if fingerprint="$(system_fingerprint)"; then
    report_untrusted "$fingerprint" "$deadline"
  fi
  sleep 5
done
fail "$PI_HOST did not come up within $UNLOCK_TIMEOUT s; check cable, power and PI_ADDRESS, then run make unlock again; if it runs, check its key with make hostkey-verify, never accept a new one blindly"
