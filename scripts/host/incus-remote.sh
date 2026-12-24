#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

require_green "$PI_LOG" "$PI_HOST"
ansible_pi -m ansible.builtin.user -a "name=$PI_ADMIN_USER groups=incus-admin append=true"

open_incus_tunnel
address="unix://$INCUS_SOCKET"
known="$(incus_remote_address)"
case "$known" in
  "$address") say "incus remote $INCUS_REMOTE exists" ;;
  "") incus remote add "$INCUS_REMOTE" "$address" </dev/null ;;
  *)
    incus remote set-url "$INCUS_REMOTE" "$address" </dev/null
    say "incus remote $INCUS_REMOTE led to $known, now it leads to $address"
    ;;
esac
incus list "$INCUS_REMOTE:" --project "$INCUS_PROJECT" --format csv -c ns </dev/null
say "OK: $PI_ADMIN_USER is in incus-admin; remote $INCUS_REMOTE reaches the Incus socket of $PI_HOST through $INCUS_SOCKET"
