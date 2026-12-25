#!/usr/bin/env bash
set -uo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)" || exit 1
# shellcheck source-path=SCRIPTDIR source=../voice/box/base.sh
. "$here/../voice/box/base.sh" || exit 1
python=/opt/walle-voice
service=walle-voice.service
alone="$units/$guard.d/alone.conf"

[ "$(id -u)" -eq 0 ] || fail "run this as root in walle's box, or run make deploy-privacy on your computer"
if systemctl is-enabled --quiet "$service" 2>/dev/null || systemctl is-active --quiet "$service"; then
  fail "the voice of walle is installed and keeps the state file itself; read journalctl -u $service when the camera stays off"
fi
command -v python3 >/dev/null || fail "Python 3 is missing in the box"

make_accounts
make_folders
[ -x "$python/bin/python" ] || python3 -m venv --without-pip "$python" || fail "cannot create $python"
if [ -e "$units/$service" ]; then
  systemctl stop "$service" || fail "cannot stop $service"
  rm -f "$units/$service" || fail "cannot remove $units/$service"
  printf 'NOTE: the voice was switched off already and is gone now; make deploy-voice brings it back\n'
fi
copy_program
install_guard
install -D -m 0644 "$here/alone.conf" "$alone" || fail "cannot install $alone"
systemctl daemon-reload || fail "systemctl daemon-reload failed"
start_guard
printf 'OK: %s keeps mute and /run/walle/state.json, without a microphone\n' "$guard"
walle-guest absent >/dev/null 2>&1 \
  || printf 'NEXT: no guest mode answers that nobody is here, so the camera stays off; run sudo walle-guest status. When guest mode is missing or older than this, install it as docs/household/daily-life.md shows\n'
