#!/usr/bin/env bash
set -uo pipefail
umask 022
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
[ "$(id -u)" -eq 0 ] || exec sudo bash "$HERE/install.sh"
EAR=walle-lookout
JUDGE=walle-judge
ETC=/etc/walle-lookout
LIB=/usr/local/lib/walle-selfcare
HOME_DIR=/var/lib/walle-lookout
KEYS="$HOME_DIR/.ssh/authorized_keys"
SYSTEM=/etc/systemd/system
UNITS=(judge.service judge.timer)
PLACES=("$LIB" "$ETC" "$KEYS" "${UNITS[@]/#/$SYSTEM/walle-}")
STAGE="$HERE"

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

account() {
  local groups others
  if ! getent passwd "$1" >/dev/null; then
    useradd --system --user-group --home-dir "$2" --shell "$3" --password '*' "$1" || fail "could not create the user $1"
  fi
  groups="$(id -Gn "$1")"
  [ "$groups" = "$1" ] || fail "the user $1 was here before and is in these groups: $groups; it may only be in its own"
  others="$(
    getent group "$1" | cut -d : -f 4
    getent passwd | awk -F : -v name="$1" -v user="$(id -u "$1")" -v group="$(id -g "$1")" '$1 != name && ($3 == user || $4 == group) { print $1 }'
  )"
  [ -z "$others" ] || fail "somebody else has the rights of the user $1: $others; take them away first"
}

# shellcheck source-path=SCRIPTDIR source=../swap.sh
. "$HERE/swap.sh" || fail "$HERE/swap.sh is missing; run make setup-lookout again"
for tool in python3 systemctl curl ping runuser useradd sshd; do
  PATH="$PATH:/usr/sbin:/sbin" command -v "$tool" >/dev/null || fail "$tool is not installed on this machine"
done
python3 -c 'import tomllib' || fail "Python 3.11 or newer is needed on this machine"
[ -s "$HERE/sign_key.pub" ] || fail "$HERE/sign_key.pub is missing"

echo "== one account takes the signs, another one judges them and writes to the owner"
account "$EAR" "$HOME_DIR" /bin/sh
account "$JUDGE" "$HOME_DIR/judge" /bin/false
install -d -m 0755 "$HOME_DIR" "$HOME_DIR/.ssh" || fail "could not create $HOME_DIR"
install -d -m 2750 -o "$EAR" -g "$JUDGE" "$HOME_DIR/state" || fail "could not create $HOME_DIR/state"
install -d -m 0700 -o "$JUDGE" -g "$JUDGE" "$HOME_DIR/judge" || fail "could not create $HOME_DIR/judge"

echo "== put the new program beside the old one and send one test message; the old one still runs"
rm -rf "${PLACES[@]/%/.next}"
install -d -m 0755 "$LIB.next" || fail "could not create $LIB.next"
cp -R "$HERE/walle_selfcare" "$LIB.next/" || fail "could not copy the program beside $LIB"
chmod -R u=rwX,go=rX "$LIB.next" || fail "could not open $LIB.next for reading"
python3 -m compileall -q "$LIB.next" || fail "the program does not fit the Python of this machine"
token="$HERE/token"
[ -s "$token" ] || token="$ETC/token"
[ -s "$token" ] || fail "$ETC/token is missing; run make setup-lookout again and paste the token"
install -d -m 0750 -g "$JUDGE" "$ETC.next" || fail "could not create $ETC.next"
install -m 0640 -g "$JUDGE" "$HERE/lookout.toml" "$ETC.next/lookout.toml" || fail "could not copy lookout.toml"
install -m 0600 -o "$JUDGE" -g "$JUDGE" "$token" "$ETC.next/token" || fail "could not copy the token"

allow() {
  printf 'restrict,command="cd %s && exec python3 -m walle_selfcare hear %s --var %s/state" %s\n' \
    "$LIB" "$1" "$HOME_DIR" "$(awk 'NR == 1 { print $1, $2 }' "$2")"
}
{
  allow alive "$HERE/sign_key.pub" && { [ ! -s "$HERE/locked_key.pub" ] || allow locked "$HERE/locked_key.pub"; }
} >"$KEYS.next" || fail "could not write the keys of the Pi"
chmod 0644 "$KEYS.next" || fail "could not open the keys of the Pi for reading"
for unit in "${UNITS[@]}"; do
  install -m 0644 "$HERE/units/$unit" "$SYSTEM/walle-$unit.next" || fail "could not copy $unit"
done
slice="$SYSTEM/user-$(id -u "$EAR").slice.d"
install -d -m 0755 "$slice" || fail "could not create $slice"
printf '[Slice]\nTasksMax=60\nMemoryMax=300M\n' >"$slice/walle.conf" || fail "could not limit what the keys of the Pi may use"
cd "$LIB.next" || fail "$LIB.next is missing"
runuser -u "$JUDGE" -- python3 -m walle_selfcare greet --etc "$ETC.next" --var "$HOME_DIR/judge" || fail "this machine cannot write to the owner; what ran before goes on"
cd / || fail "could not leave $LIB.next"

echo "== put the new program in its place"
remember walle-judge.timer
swap || fail "could not put the new program in its place"
systemctl daemon-reload || fail "systemd does not take the units"
systemctl enable --now walle-judge.timer || fail "the timer does not start"
systemctl start walle-judge.service || fail "the first look failed; read journalctl -u walle-judge.service"
DONE=yes
echo "OK: this machine looks every minute whether walle fell silent"
