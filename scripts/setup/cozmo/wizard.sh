#!/usr/bin/env bash
set -uo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=/dev/null
. "$HERE/../../config.sh" || exit 1
# shellcheck source=/dev/null
. "$HERE/../../lib.sh" || exit 1
# shellcheck source=/dev/null
. "$HERE/../wizard.sh" || exit 1

ACCESS="$WALLE_ROOT/access.yml"
PI_VARS="$INVENTORY_DIR/host_vars/$PI_HOST.yml"
INSTANCE_VARS="$INVENTORY_DIR/host_vars/$INSTANCE_HOST.yml"

answer() {
  local reply
  reply="$(ask "$1")"
  [ -n "$reply" ] || fail "nothing was typed; run the wizard again"
  printf '%s' "$reply"
}

find_adapters() {
  local report
  report="$(bash "$WALLE_ROOT/scripts/pi/run.sh" wifi-adapters)" ||
    fail "the Pi does not answer; run make unlock and make hostkey-verify first, then the wizard again"
  mapfile -t adapters < <(grep -oE 'ADAPTER [A-Za-z0-9_.-]+ usb (pi|box)' <<<"$report" | cut -d' ' -f2 | sort -u)
}

choose_adapter() {
  local confirm
  if [ "${#adapters[@]}" -eq 1 ]; then
    adapter="${adapters[0]}"
    confirm="$(answer "The Pi sees one WiFi stick, named $adapter. Is it free for the robot? Type yes to go on: ")" || exit 1
    [ "$confirm" = yes ] || fail "stopped, nothing was written"
    return 0
  fi
  tell "The Pi sees these WiFi sticks: ${adapters[*]}"
  adapter="$(answer "Type the name of the one for the robot: ")" || exit 1
  [[ " ${adapters[*]} " == *" $adapter "* ]] || fail "'$adapter' is none of them; run the wizard again"
}

ask_network() {
  while :; do
    network="$(answer "First line on its face, for example Cozmo_12AB34: ")" || exit 1
    network="${network//[[:space:]]/}"
    network="${network^^}"
    network="Cozmo_${network#COZMO_}"
    [[ ! "$network" =~ ^Cozmo_[0-9A-F]{6}$ ]] || return 0
    tell "This is not the name of a Cozmo. After Cozmo_ come 6 signs, each from 0 to 9 or from A to F. Please try again."
  done
}

ask_password() {
  while :; do
    ask_secret "Second line on its face, the password: "
    WIZARD_SECRET="${WIZARD_SECRET//[[:space:]]/}"
    WIZARD_SECRET="${WIZARD_SECRET^^}"
    [[ ! "$WIZARD_SECRET" =~ ^[0-9A-F]{12}$ ]] || return 0
    tell "This is not the password of a Cozmo. It has 12 signs, each from 0 to 9 or from A to F." \
      "A round sign is always the digit 0, never the letter O. Please try again."
  done
}

wizard_require
for file in "$ACCESS" "$PI_VARS" "$INSTANCE_VARS"; do
  [ -f "$file" ] || fail "$file is missing; run make render and make provision first"
done

step "1 of 5: plug the WiFi stick in"
tell "Cozmo opens its own WiFi. walle's box joins it with a second WiFi adapter, so it never loses its own way to the internet." \
  "Plug the WiFi stick into a USB port of the Pi. Any stick for 2.4 GHz will do."
pause
adapters=()
find_adapters
[ "${#adapters[@]}" -gt 0 ] || fail "the Pi sees no WiFi stick on USB; try another port, wait ten seconds and run the wizard again"
choose_adapter

step "2 of 5: wake Cozmo"
tell "  1. Put the charger on a table and plug it in. Keep 30 cm of free table in front of it." \
  "  2. Put Cozmo on the charger. Its face lights up." \
  "  3. Move its lift up and down once, slowly, by hand." \
  "Now its face shows the name of its WiFi and the password."
pause

step "3 of 5: type what its face shows"
ask_network
tell "You will not see the password while you type; that is normal."
ask_password

step "4 of 5: choose the quiet hours"
tell "In the quiet hours Cozmo makes no sound and does not drive."
quiet_from="$(answer "They begin at, for example 21:00: ")" || exit 1
quiet_to="$(answer "They end at, for example 07:00: ")" || exit 1
timezone="$(answer "Your time zone, for example Europe/Berlin: ")" || exit 1

step "5 of 5: lock the password away and write the lines"
vaulted="$(vault_secret wifi_password)" || exit 1
unset WIZARD_SECRET
printf '%s\n' "$vaulted" | PYTHONPATH="$HERE/..:$WALLE_ROOT/scripts/agent/cozmo" "$PYTHON_BIN" \
  "$HERE/write_inventory.py" --access "$ACCESS" --pi "$PI_VARS" \
  --instance "$INSTANCE_VARS" --instance-host "$INSTANCE_HOST" --adapter "$adapter" --network "$network" \
  --quiet-from "$quiet_from" --quiet-to "$quiet_to" --timezone "$timezone" ||
  fail "nothing was written; correct what the line above names and run the wizard again"

tell "" "=== Done ===" \
  "access.yml now says what the box may use, and your inventory holds the rest. The password is encrypted with your vault password." \
  "Read the change with: git diff access.yml" \
  "Then install it, in this order:" \
  "  make check-inventory" \
  "  make deploy-pi      gives the WiFi stick to the box" \
  "  make deploy-cozmo   installs the service in the box"
