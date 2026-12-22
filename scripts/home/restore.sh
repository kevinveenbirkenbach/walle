#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

[ -f "$HOME_LIVE/zigbee-network.json" ] || fail "$HOME_LIVE/zigbee-network.json is missing; there is no saved network"
recap_green "$HOME_LOG" "$HOME_HOST" || fail "the box $HOME_HOST is not deployed; run make deploy-home first"
incus_remote_exists || fail "incus remote $INCUS_REMOTE is missing; run make incus-remote first"
require_trusted_pi

find_stick || exit 1
put_box
run_deploy "$PI_HOST" "$PI_LOG"
open_incus_tunnel
wizard serial | in_home sh -c 'cat >/etc/walle-zigbee-serial && systemctl restart walle-zigbee.service' ||
  fail "$HOME_HOST does not take the new stick"
with_hub restore
