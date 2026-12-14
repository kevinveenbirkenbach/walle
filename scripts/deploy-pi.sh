#!/usr/bin/env bash
# Param: PI_HOST PI_TARGET INVENTORY_DIR MIN_FREE_GB PI_LOG DEPLOY_EXTRA_ARGS  see config.sh
set -euo pipefail
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"
# shellcheck source-path=SCRIPTDIR
. "$(dirname "${BASH_SOURCE[0]}")/lib.sh"

assert_no_placeholders "$INVENTORY_DIR/host_vars/$PI_HOST.yml"
free_gb="$(ssh_pi df --output=avail -BG / | tail -n 1 | tr -dc '0-9')"
if [ "${free_gb:-0}" -lt "$MIN_FREE_GB" ]; then
  fail "only ${free_gb:-0} GB free on / of $PI_HOST, $MIN_FREE_GB GB needed; grow the root partition first"
fi
say "$free_gb GB free on / of $PI_HOST"
run_deploy "$PI_HOST" "$PI_LOG"
