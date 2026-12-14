#!/usr/bin/env bash
# Param: none beyond config.sh; runs the Pi deploy, the Incus remote, the local DNS entries and the instance deploy in order, stopping at the first failure
set -euo pipefail
here="$(dirname "${BASH_SOURCE[0]}")"

printf '== step 1/4: deploy the Pi\n'
bash "$here/deploy-pi.sh"
printf '== step 2/4: incus remote\n'
bash "$here/incus-remote.sh"
printf '== step 3/4: local DNS\n'
bash "$here/local-dns.sh"
printf '== step 4/4: deploy the instance\n'
bash "$here/deploy-instance.sh"
printf 'OK: Pi, incus remote, local DNS and instance green\n'
