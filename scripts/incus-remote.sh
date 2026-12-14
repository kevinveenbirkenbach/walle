#!/usr/bin/env bash
# Param: PI_HOST PI_ADMIN_USER PI_LOG INCUS_REMOTE INCUS_PROJECT INCUS_SOCKET  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

require_green "$PI_LOG" "$PI_HOST"
ansible_pi -m ansible.builtin.user -a "name=$PI_ADMIN_USER groups=incus-admin append=true"

open_incus_tunnel
if incus_remote_exists; then
  say "incus remote $INCUS_REMOTE exists"
else
  incus remote add "$INCUS_REMOTE" "unix://$INCUS_SOCKET" </dev/null
fi
incus list "$INCUS_REMOTE:" --project "$INCUS_PROJECT" --format csv -c ns </dev/null
say "OK: $PI_ADMIN_USER is in incus-admin; remote $INCUS_REMOTE reaches the Incus socket of $PI_HOST through $INCUS_SOCKET"
