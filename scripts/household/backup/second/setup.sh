#!/usr/bin/env bash
# Param: $1 - name of the user the Pi logs in as; it is created when it is missing
# Param: $2 - public key of the Pi
set -uo pipefail
USER_NAME="${1:?usage: setup.sh <user> <public key>}"
PUBLIC="${2:?usage: setup.sh <user> <public key>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROGRAMS=/usr/local/lib/walle-copies
MONTHS=7

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

home_of() {
  getent passwd "$USER_NAME" | cut -d: -f6
}

files() {
  install -d -m 755 "$PROGRAMS" "$1" &&
    install -m 755 "$HERE/serve.sh" "$HERE/tidy.sh" "$PROGRAMS/" &&
    printf 'restrict,command="%s/serve.sh" %s\n' "$PROGRAMS" "$PUBLIC" >"$1/authorized_keys" &&
    chown -R root:root "$1" &&
    chmod 644 "$1/authorized_keys"
}

units() {
  cat >/etc/systemd/system/walle-copies.service <<UNIT
[Unit]
Description=Delete months of copies of walle that are too old

[Service]
Type=oneshot
User=$USER_NAME
ExecStart=$PROGRAMS/tidy.sh $MONTHS
UNIT
  cat >/etc/systemd/system/walle-copies.timer <<UNIT
[Unit]
Description=Daily look for old months of copies of walle

[Timer]
OnCalendar=*-*-* 06:40
Persistent=true

[Install]
WantedBy=timers.target
UNIT
  systemctl daemon-reload && systemctl enable --now walle-copies.timer
}

[ "$(id -u)" -eq 0 ] || fail "setup.sh needs root"
[[ "$USER_NAME" =~ ^[a-z_][a-z0-9_-]{0,31}$ ]] || fail "'$USER_NAME' is no user name"
[[ "$PUBLIC" =~ ^ssh-ed25519\ [A-Za-z0-9+/=]+(\ [A-Za-z0-9._-]+)?$ ]] || fail "the second value is no public key"
command -v systemctl >/dev/null || fail "this server has no systemd, which deletes the old months"
command -v rclone >/dev/null || apt-get install -y rclone || fail "could not install rclone"
if ! id "$USER_NAME" >/dev/null 2>&1; then
  { useradd --create-home --shell /bin/sh "$USER_NAME" &&
    install -d -o "$USER_NAME" -g "$USER_NAME" -m 700 "$(home_of)/walle-copies"; } || fail "could not create $USER_NAME"
fi
home="$(home_of)"
if [ ! -d "$home/walle-copies" ]; then
  grep -qsF "$PROGRAMS/serve.sh" "$home/.ssh/authorized_keys" ||
    fail "$USER_NAME exists already and was not made for the copies; write the name of a new user into BACKUP_SECOND"
  install -d -o "$USER_NAME" -g "$USER_NAME" -m 700 "$home/walle-copies" || fail "could not create the folder of the copies"
fi
files "$home/.ssh" || fail "could not write the files"
units || fail "could not start the timer that deletes old months"
echo "OK: the Pi may add copies as $USER_NAME, and only this server deletes them, after $MONTHS months"
