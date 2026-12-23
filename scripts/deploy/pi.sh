#!/usr/bin/env bash
set -euo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

assert_no_placeholders "$INVENTORY_DIR/host_vars/$PI_HOST.yml"
check_access pi "$PI_HOST"
require_trusted_pi
df_output="$(ssh_pi df --output=avail -BG /)" || fail "could not read the free disk space of $PI_HOST over SSH"
free_gb="$(tail -n 1 <<<"$df_output" | tr -dc '0-9')"
[ -n "$free_gb" ] || fail "could not parse the free disk space of $PI_HOST from: $df_output"
if [ "$free_gb" -lt "$MIN_FREE_GB" ]; then
  fail "only $free_gb GB free on / of $PI_HOST, $MIN_FREE_GB GB needed; grow the root partition first"
fi
say "$free_gb GB free on / of $PI_HOST"
run_deploy "$PI_HOST" "$PI_LOG"
