#!/usr/bin/env bash
set -euo pipefail
here="$(dirname "${BASH_SOURCE[0]}")"

printf '== step 1/4: deploy the Pi\n'
bash "$here/pi.sh"
printf '== step 2/4: incus remote\n'
bash "$here/../host/incus-remote.sh"
printf '== step 3/4: local DNS\n'
bash "$here/../host/local-dns.sh"
printf '== step 4/4: deploy the instance\n'
bash "$here/instance.sh"
printf 'OK: Pi, incus remote, local DNS and instance green\n'
