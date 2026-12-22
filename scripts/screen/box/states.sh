#!/usr/bin/env bash
set -uo pipefail

# Param: $1 - the settings file of the screen, e.g. /etc/walle/screen.env
# Param: $2 - seconds each state stays on the screen
# Param: $3 - a folder only root can write, e.g. /run; the private state file is made below it

fail() {
  echo "ERROR: $1" >&2
  exit 1
}

[ "$#" -eq 3 ] || fail "usage: states.sh <settings file> <seconds per state> <folder only root can write>"
settings=$1
seconds=$2
base=$3
[ -f "$settings" ] || fail "$settings is missing; run make screen-install first"
[ -d "$base" ] || fail "$base is no folder; name one that only root can write"
grep -q '^SCREEN_STATE_FILE=' "$settings" || fail "SCREEN_STATE_FILE is missing in $settings"
kiosk=$(sed -n 's/^SCREEN_KIOSK_UNIT=//p' "$settings")
[ -n "$kiosk" ] || fail "SCREEN_KIOSK_UNIT is missing in $settings"
folder=$(mktemp -d "$base/walle-screen-states.XXXXXX") || fail "no private folder could be made below $base"
chmod 755 "$folder" || fail "$folder cannot be opened for the kiosk to read"
cp -p "$settings" "$folder/kept.env" || fail "$settings cannot be copied; nothing was changed"

restore() {
  if cp "$folder/kept.env" "$settings"; then
    rm -rf "$folder"
  else
    echo "ERROR: $settings could not be put back; copy $folder/kept.env over it by hand" >&2
  fi
  systemctl restart "$kiosk" || echo "ERROR: $kiosk did not start again; see journalctl -u $kiosk" >&2
}

trap restore EXIT
trap 'exit 1' INT TERM

sed "s|^SCREEN_STATE_FILE=.*|SCREEN_STATE_FILE=$folder/state.json|" "$folder/kept.env" > "$folder/test.env" || fail "the test settings cannot be written"
cp "$folder/test.env" "$settings" || fail "$settings cannot be written"
systemctl restart "$kiosk" || fail "$kiosk did not start again; see journalctl -u $kiosk"
sleep "$seconds"
for state in listening thinking speaking muted guest hot idle; do
  printf '{"state":"%s","since":"%s","by":"states-test"}' "$state" "$(date -u +%FT%TZ)" > "$folder/next.json" || fail "the state cannot be written"
  mv "$folder/next.json" "$folder/state.json" || fail "the state cannot be put in place"
  echo "$state"
  sleep "$seconds"
done
