#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - the systemd service of the voice; it stays off, also after a restart, until every check passes

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

[ $# -eq 1 ] || fail "usage: start.sh <service>"
service="$1"

systemctl disable --now "$service" || fail "cannot stop $service"
walle-voice settings || fail "correct the settings, then run this again"
walle-voice check || fail "walle does not listen, because the lines above are not solved; run this again after that"
if ! systemctl enable --now "$service"; then
  systemctl disable --now "$service"
  fail "$service did not start and stays off; read journalctl -u $service"
fi
printf 'OK: %s runs; say "Hey walle", or mute him with sudo walle-voice mute\n' "$service"
