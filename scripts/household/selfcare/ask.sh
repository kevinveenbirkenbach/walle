#!/usr/bin/env bash
# Param: $1 - task of the program on the Pi: why, limits, limits-off, memory or start-program
# Param: $2 - only for start-program: name of the program
set -uo pipefail
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../../config.sh"
# shellcheck source=/dev/null
. "$(dirname "${BASH_SOURCE[0]}")/../../lib.sh"

more=""
if [ "$1" = start-program ]; then
  [[ "$2" =~ ^[a-z0-9@.-]+$ ]] || fail "write the name of the program behind it, such as make start-program PROGRAM=walle-voice"
  more="--program=$2"
fi
ask="python3 -m walle_selfcare $1 --root / --instance $INSTANCE_HOST --project $INCUS_PROJECT --etc /etc/walle-selfcare --var /var/lib/walle-selfcare $more"
said="$(ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.command \
  -a "chdir=/usr/local/lib/walle-selfcare $ask")" || fail "$PI_HOST did not do it; is make setup-selfcare done, and is the Pi on? $said"
printf '%s\n' "${said#*$'\n'}"
