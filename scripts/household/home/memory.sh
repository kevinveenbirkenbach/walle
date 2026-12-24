#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=config.sh
. "$(dirname "${BASH_SOURCE[0]}")/config.sh"

ANSIBLE_STDOUT_CALLBACK=ansible.builtin.minimal ansible_pi -m ansible.builtin.script \
  -a "$WALLE_ROOT/scripts/household/home/remote/memory.sh" || fail "could not measure the memory of $PI_HOST"
