#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

say "this changes how $PI_HOST starts: before the disk is unlocked he tells the second machine that he waits for the passphrase"
read -rp "Type yes to go on: " answer </dev/tty || fail "no terminal to ask"
[ "$answer" = yes ] || fail "stopped; nothing was changed"
bash "$WALLE_ROOT/scripts/pi/run.sh" selfcare/locked || fail "the boot sign is not installed on $PI_HOST; read the line that starts with FAIL"
say "OK: stay close to the Pi for the next restart and run make unlock as always"
