#!/usr/bin/env bash
set -uo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$(id -u)" -eq 0 ] || exec sudo bash "$HERE/install.sh"
NAME=walle-lookout
ETC=/etc/walle-lookout
LIB=/usr/local/lib/walle-selfcare
HOME_DIR=/var/lib/walle-lookout
trap 'rm -rf "$HERE"' EXIT

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

for tool in python3 systemctl curl ping runuser useradd sshd; do
  PATH="$PATH:/usr/sbin:/sbin" command -v "$tool" >/dev/null || fail "$tool is not installed on this machine"
done
python3 -c 'import tomllib' || fail "Python 3.11 or newer is needed on this machine"
[ -s "$HERE/sign_key.pub" ] || fail "$HERE/sign_key.pub is missing"

getent passwd "$NAME" >/dev/null || useradd --system --user-group --home-dir "$HOME_DIR" --shell /bin/sh --password '*' "$NAME" || fail "could not create the user $NAME"
install -d -m 0755 "$HOME_DIR" "$HOME_DIR/.ssh" "$LIB" || fail "could not create $HOME_DIR"
install -d -m 0700 -o "$NAME" -g "$NAME" "$HOME_DIR/state" || fail "could not create $HOME_DIR/state"
install -d -m 0750 -g "$NAME" "$ETC" || fail "could not create $ETC"

rm -rf "$LIB/walle_selfcare"
cp -R "$HERE/walle_selfcare" "$LIB/" || fail "could not copy the program to $LIB"
chmod -R u=rwX,go=rX "$LIB" || fail "could not open $LIB for reading"
python3 -m compileall -q "$LIB" || fail "the program does not fit the Python of this machine"
install -m 0640 -g "$NAME" "$HERE/lookout.toml" "$ETC/lookout.toml" || fail "could not copy lookout.toml"
if [ -s "$HERE/token" ]; then
  install -m 0640 -g "$NAME" "$HERE/token" "$ETC/token" || fail "could not copy the token"
fi
[ -s "$ETC/token" ] || fail "$ETC/token is missing; run make setup-lookout again and paste the token"

allow() {
  printf 'restrict,command="cd %s && exec python3 -m walle_selfcare hear %s --etc %s --var %s/state" %s\n' \
    "$LIB" "$1" "$ETC" "$HOME_DIR" "$(awk 'NR == 1 { print $1, $2 }' "$2")"
}
{
  allow alive "$HERE/sign_key.pub"
  [ ! -s "$HERE/locked_key.pub" ] || allow locked "$HERE/locked_key.pub"
} >"$HOME_DIR/.ssh/authorized_keys" || fail "could not write the keys of the Pi"
chmod 0644 "$HOME_DIR/.ssh/authorized_keys"

cd "$LIB" || fail "$LIB is missing"
runuser -u "$NAME" -- python3 -m walle_selfcare greet --etc "$ETC" --var "$HOME_DIR/state" || fail "this machine cannot write to the owner"
for unit in judge.service judge.timer; do
  install -m 0644 "$HERE/units/$unit" "/etc/systemd/system/walle-$unit" || fail "could not install $unit"
done
slice="/etc/systemd/system/user-$(id -u "$NAME").slice.d"
install -d -m 0755 "$slice" || fail "could not create $slice"
printf '[Slice]\nTasksMax=60\nMemoryMax=300M\n' >"$slice/walle.conf" || fail "could not limit what the keys of the Pi may use"
systemctl daemon-reload || fail "systemd does not take the units"
systemctl enable --now walle-judge.timer || fail "the timer does not start"
echo "OK: this machine looks every minute whether walle fell silent"
