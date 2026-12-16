#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

open_incus_tunnel
incus info "$INCUS_REMOTE:" >/dev/null </dev/null || fail "incus on $PI_HOST does not answer through $INCUS_SOCKET"
say "tunnel open: use 'incus list $INCUS_REMOTE: --all-projects' in another terminal; Ctrl-C closes it"
wait "$TUNNEL_PID"
