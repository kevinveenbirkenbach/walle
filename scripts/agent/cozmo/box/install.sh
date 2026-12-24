#!/usr/bin/env bash
# Param: stdin - five lines: the settings of the service as JSON, the WiFi adapter, the network name, its password, the key of the speech gateway
set -uo pipefail

SOURCE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR=/opt/walle-cozmo
CONFIG=/etc/walle-cozmo
ACCOUNT=walle-cozmo
UNITS=(walle-cozmo-wifi walle-cozmo)
UNIT_DIR=/etc/systemd/system
STARTED_WITHIN=30

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

read_lines() {
  local name
  if ! { IFS= read -r settings && IFS= read -r adapter && IFS= read -r network && IFS= read -r wifi_key &&
    IFS= read -r speech_key; }; then
    fail "stdin holds fewer than five lines; run make deploy-cozmo on the control host"
  fi
  for name in settings adapter network wifi_key speech_key; do
    [ -n "${!name}" ] || fail "line $name on stdin is empty; run make deploy-cozmo on the control host"
  done
}

install_packages() {
  local missing=() package
  for package in wpasupplicant iw iproute2 nftables python3-venv tzdata; do
    [[ "$(dpkg-query -W -f '${Status}' "$package" 2>/dev/null)" == *'ok installed' ]] || missing+=("$package")
  done
  [ "${#missing[@]}" -gt 0 ] || return 0
  apt-get update -q || fail "apt-get update failed"
  DEBIAN_FRONTEND=noninteractive apt-get install -y -q --no-install-recommends "${missing[@]}" ||
    fail "apt-get could not install ${missing[*]}"
}

create_account() {
  getent group hermes >/dev/null || fail "the box has no group hermes, who gives the orders; run make deploy-instance first"
  getent passwd "$ACCOUNT" >/dev/null && return 0
  useradd --system --no-create-home --shell /usr/sbin/nologin "$ACCOUNT" || fail "the user $ACCOUNT cannot be created"
}

install_library() {
  local wanted pip=("$HOME_DIR/venv/bin/python" -I -m pip --disable-pip-version-check install --require-hashes)
  wanted="$(cat "$SOURCE/requirements/build.txt" "$SOURCE/requirements/run.txt" <(python3 -V) | sha256sum)" ||
    fail "the lists in $SOURCE/requirements cannot be read"
  if [ -f "$HOME_DIR/venv/pins" ] && [ "$(<"$HOME_DIR/venv/pins")" = "$wanted" ]; then
    return 0
  fi
  python3 -m venv --clear "$HOME_DIR/venv" || fail "python3 cannot create $HOME_DIR/venv"
  "${pip[@]}" --only-binary :all: -r "$SOURCE/requirements/build.txt" || fail "the build tool does not match its pin"
  "${pip[@]}" --no-deps --no-build-isolation -r "$SOURCE/requirements/run.txt" || fail "a library does not match its pin"
  printf '%s\n' "$wanted" >"$HOME_DIR/venv/pins" || fail "$HOME_DIR/venv/pins cannot be written"
}

install_program() {
  local site
  site="$("$HOME_DIR/venv/bin/python" -I -c 'import sysconfig; print(sysconfig.get_path("purelib"))')" ||
    fail "$HOME_DIR/venv has no folder for libraries"
  rm -rf "$site/walle_cozmo" || fail "$site/walle_cozmo cannot be replaced"
  cp -R "$SOURCE/walle_cozmo" "$site/walle_cozmo" || fail "$site/walle_cozmo cannot be written"
  chmod -R u=rwX,go=rX "$HOME_DIR" || fail "the rights of $HOME_DIR cannot be set"
  install -m 0755 "$SOURCE/box/command.sh" /usr/local/bin/walle-cozmo || fail "walle-cozmo cannot be installed"
}

write_config() {
  install -d -m 0755 "$CONFIG" || fail "$CONFIG cannot be created"
  printf '%s\n' "$settings" >"$CONFIG/settings.json" || fail "$CONFIG/settings.json cannot be written"
  printf 'WIFI_INTERFACE=%s\nWIFI_NETWORK=%s\n' "$adapter" "$network" >"$CONFIG/wifi.env" ||
    fail "$CONFIG/wifi.env cannot be written"
  printf '%s' "$wifi_key" | bash "$SOURCE/box/seal.sh" "$UNIT_DIR/walle-cozmo-wifi.service.d" wifi-key ||
    fail "systemd-creds could not lock the WiFi password away"
  printf '%s' "$speech_key" | bash "$SOURCE/box/seal.sh" "$UNIT_DIR/walle-cozmo.service.d" speech-key ||
    fail "systemd-creds could not lock the speech key away"
}

install_unit() {
  install -m 0644 "$SOURCE/box/units/$1.service" "$UNIT_DIR/$2.service" || fail "$2.service cannot be written to $UNIT_DIR"
}

start_units() {
  local deadline=$((SECONDS + STARTED_WITHIN))
  install_unit wifi walle-cozmo-wifi
  install_unit robot walle-cozmo
  systemctl daemon-reload || fail "systemd does not read its units again"
  systemctl enable "${UNITS[@]}" || fail "the units cannot be switched on"
  systemctl restart "${UNITS[@]}" || fail "the units do not start; read journalctl -u walle-cozmo -u walle-cozmo-wifi"
  until [ -S /run/walle-cozmo/orders.sock ] && systemctl is-active --quiet "${UNITS[@]}"; do
    [ "$SECONDS" -lt "$deadline" ] || fail "the service does not answer; read journalctl -u walle-cozmo -u walle-cozmo-wifi"
    sleep 1
  done
}

[ "$(id -u)" -eq 0 ] || fail "install.sh needs root in the box"
read_lines
install_packages
create_account
install_library
install_program
write_config
start_units
runuser -u "$ACCOUNT" -- "$HOME_DIR/venv/bin/python" -I -m walle_cozmo.house "$CONFIG/settings.json" ||
  fail "cannot check camera readiness as $ACCOUNT"
printf 'OK: walle-cozmo is installed and waits for the robot\n'
