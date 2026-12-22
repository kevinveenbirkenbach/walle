#!/usr/bin/env bash
set -uo pipefail
# shellcheck source-path=SCRIPTDIR source=../config.sh
. "$(dirname "${BASH_SOURCE[0]}")/../config.sh"
# shellcheck source-path=SCRIPTDIR source=../lib.sh
. "$(dirname "${BASH_SOURCE[0]}")/../lib.sh"

SECONDS_TO_WAIT=120
NOTHING_NEW=3
NO_GAMEPAD=4
work="$(mktemp -d)" || fail "cannot create a work folder"
trap 'rm -rf "$work"' EXIT

gamepad() {
  (cd "$WALLE_ROOT" && "$PYTHON_BIN" -m scripts.gamepad.cli "$@" </dev/null)
}

look() {
  ssh_pi "$(cat "$WALLE_ROOT/scripts/gamepad/look.sh")" >"$1" || fail "cannot list the USB devices of $PI_HOST"
}

wait_for_gamepad() {
  local end=$((SECONDS + SECONDS_TO_WAIT)) status=$NOTHING_NEW
  while [ "$SECONDS" -lt "$end" ]; do
    look "$work/now"
    status=0
    gamepad find "$work/before" "$work/now" >"$work/found" || status=$?
    case "$status" in
      0) return 0 ;;
      "$NOTHING_NEW" | "$NO_GAMEPAD") sleep 2 ;;
      *) exit 1 ;;
    esac
  done
  [ "$status" -eq "$NOTHING_NEW" ] || fail "new on $PI_HOST: $(tr '\t\n' ' ;' <"$work/found") but it has no gamepad buttons; switch the gamepad on, or to its X mode, and start again. Nothing was written"
  fail "no new USB device on $PI_HOST in $SECONDS_TO_WAIT seconds; a Bluetooth gamepad needs its cable or a USB dongle. Nothing was written"
}

require_trusted_pi
read -rp "Unplug the gamepad from $PI_HOST, then press Enter: " _ </dev/tty || fail "make add-gamepad needs a terminal"
look "$work/before"
say "now plug the gamepad into $PI_HOST and switch it on; waiting $SECONDS_TO_WAIT seconds"
wait_for_gamepad
while IFS=$'\t' read -r usb_id name; do
  say "found: $name, $usb_id"
  gamepad enter "$WALLE_ROOT/access.yml" "$CHECK_PI_VARS" "$INSTANCE_HOST" "$usb_id" "$name" || fail "$name was not written"
done <"$work/found"
say "OK: next: make check-inventory, then make deploy-pi; the gamepad reaches the box after that deploy"
