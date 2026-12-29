#!/usr/bin/env bash
# Param: stdin - the settings of the wallet as JSON
set -uo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR=/opt/walle-wallet
PROGRAM="$HOME_DIR/program"
COMMAND=/usr/local/bin/walle-wallet
CONFIG=/etc/walle-wallet
ACCOUNT=walle-wallet
UNIT_DIR=/etc/systemd/system

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

create_account() {
  getent passwd "$ACCOUNT" >/dev/null && return 0
  useradd --system --no-create-home --shell /usr/sbin/nologin "$ACCOUNT" || fail "the user $ACCOUNT cannot be created"
}

lay_out_program() {
  rm -rf "$PROGRAM.new" || fail "$PROGRAM.new cannot be replaced"
  install -d -m 0755 "$PROGRAM.new" || fail "$HOME_DIR cannot be written"
  cp -R "$SOURCE/walle_wallet" "$PROGRAM.new/walle_wallet" || fail "$PROGRAM.new cannot be written"
  install -m 0644 "$SOURCE/box/start.py" "$PROGRAM.new/__main__.py" || fail "$PROGRAM.new cannot be written"
  chmod -R u=rwX,go=rX "$PROGRAM.new" || fail "the rights of $PROGRAM.new cannot be set"
}

check_settings() {
  install -d -m 0755 "$CONFIG" || fail "$CONFIG cannot be created"
  (umask 077 && cat >"$CONFIG/settings.json.new") || fail "the settings cannot be written"
  /usr/bin/python3 -I "$PROGRAM.new" settings "$CONFIG/settings.json.new" ||
    fail "the settings do not fit, so the wallet stays as it was; read the line above"
}

take_over() {
  rm -rf "$PROGRAM" || fail "$PROGRAM cannot be replaced"
  mv "$PROGRAM.new" "$PROGRAM" || fail "$PROGRAM cannot be replaced"
  mv "$CONFIG/settings.json.new" "$CONFIG/settings.json" || fail "the settings cannot be written"
  install -d -m 0755 "$HOME_DIR/bank" || fail "$HOME_DIR/bank cannot be written"
  install -m 0644 "$SOURCE/box/bank.sh" "$SOURCE/box/bank.py" "$HOME_DIR/bank/" || fail "$HOME_DIR/bank cannot be written"
  install -m 0755 "$SOURCE/box/command.sh" "$COMMAND" || fail "walle-wallet cannot be installed"
}

start_units() {
  local unit
  for unit in look.service look.timer bank.service; do
    install -m 0644 "$SOURCE/box/units/$unit" "$UNIT_DIR/walle-wallet-$unit" || fail "walle-wallet-$unit cannot be written"
  done
  systemctl daemon-reload || fail "systemd does not read its units again"
  systemctl enable --now walle-wallet-look.timer || fail "the timer cannot be switched on"
  if grep -q '"server": "127.0.0.1:' "$CONFIG/settings.json"; then
    systemctl enable --now walle-wallet-bank.service || fail "the play bank of Handshake cannot be switched on"
  else
    systemctl disable --now walle-wallet-bank.service || fail "the play bank of Handshake cannot be switched off"
  fi
}

[ "$(id -u)" -eq 0 ] || fail "install.sh needs root in the box"
bash "$SOURCE/box/programs.sh" </dev/null || exit 1
create_account
lay_out_program
check_settings
take_over
start_units
printf 'OK: walle-wallet is installed\n'
