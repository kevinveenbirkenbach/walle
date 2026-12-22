#!/usr/bin/env bash
set -uo pipefail

# Param: $1 - the settings file of the screen, e.g. /etc/walle/screen.env; it is only read
# Param: $2 - seconds each state stays on the screen
# Param: $3 - a folder only root can write, e.g. /run; the private state file is made below it
# Param: $4 - systemd's folder for units that a reboot forgets, e.g. /run/systemd/system

fail() {
  echo "ERROR: $1" >&2
  exit 1
}

[ "$#" -eq 4 ] || fail "usage: states.sh <settings file> <seconds per state> <folder only root can write> <runtime unit folder>"
settings=$1
seconds=$2
base=$3
units=$4
[ -f "$settings" ] || fail "$settings is missing; run make screen-install first"
[ -d "$base" ] || fail "$base is no folder; name one that only root can write"
[ -d "$units" ] || fail "$units is no folder; name systemd's folder for runtime units"
grep -q '^SCREEN_STATE_FILE=' "$settings" || fail "SCREEN_STATE_FILE is missing in $settings"
kiosk=$(sed -n 's/^SCREEN_KIOSK_UNIT=//p' "$settings")
[ -n "$kiosk" ] || fail "SCREEN_KIOSK_UNIT is missing in $settings"
exec 9>"$base/walle-screen-states.lock" || fail "$base/walle-screen-states.lock cannot be written; run this as root"
flock -n 9 || fail "another run of this test is going on; wait until it has ended"
[ "$(walle-screen)" = face ] || fail "the screen does not show the face; run 'walle-screen show face' first, and never run this test while guests are there"
rm -rf "$base"/walle-screen-states.??????
folder=$(mktemp -d "$base/walle-screen-states.XXXXXX") || fail "no private folder could be made below $base"
chmod 755 "$folder" || fail "$folder cannot be opened for the kiosk to read"
override="$units/$kiosk.d"

show() {
  printf '{"state":"%s","since":"%s","by":"states-test"}' "$1" "$(date -u +%FT%TZ)" >"$folder/next.json" || fail "the state cannot be written"
  mv "$folder/next.json" "$folder/state.json" || fail "the state cannot be put in place"
}

restore() {
  rm -f "$override/states.conf"
  rmdir "$override" 2>/dev/null
  systemctl daemon-reload || echo "ERROR: systemd did not read its units again; run systemctl daemon-reload" >&2
  systemctl restart "$kiosk" || echo "ERROR: $kiosk did not start again; see journalctl -u $kiosk" >&2
  rm -rf "$folder"
}

trap restore EXIT
trap 'exit 1' INT TERM HUP

show idle
sed "s|^SCREEN_STATE_FILE=.*|SCREEN_STATE_FILE=$folder/state.json|" "$settings" >"$folder/test.env" || fail "the test settings cannot be written"
mkdir -p "$override" || fail "$override cannot be made"
printf '[Service]\nEnvironment=WALLE_SCREEN_CONFIG=%s\n' "$folder/test.env" >"$override/states.conf" || fail "$override/states.conf cannot be written"
systemctl daemon-reload || fail "systemd did not read its units again"
systemctl restart "$kiosk" || fail "$kiosk did not start again; see journalctl -u $kiosk"
sleep "$seconds"
for state in listening thinking speaking muted guest hot idle; do
  show "$state"
  echo "$state"
  sleep "$seconds"
done
