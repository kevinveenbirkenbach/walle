#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

ask="python3 -m walle_selfcare why --root / --instance $INSTANCE_HOST --project $INCUS_PROJECT --etc /etc/walle-selfcare --var /var/lib/walle-selfcare"
said="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.command \
  -a "chdir=/usr/local/lib/walle-selfcare $ask")" || fail "no answer from $PI_HOST; is make setup-selfcare done? $said"
printf '%s\n' "${said#*$'\n'}"
