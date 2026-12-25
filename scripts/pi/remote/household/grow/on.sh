#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in
# Param: $2 - Incus project of that instance
# Param: $3... - messenger that brings the messages, or nothing to keep the one from before
set -uo pipefail
umask 077
INSTANCE="$1"
PROJECT="$2"
shift 2
NEWS="$*"
NEW=/usr/local/lib/walle-grow.new
LIB=/usr/local/lib/walle-grow
ETC=/etc/walle-grow
VAR=/var/lib/walle-grow
SYSTEM=/etc/systemd/system

fail() {
  printf 'FAIL: %s\n' "$*"
  exit 1
}

command -v git >/dev/null || fail "git is not installed on the Pi; run: apt install git"
[ -d "$NEW/walle_guard" ] || fail "$NEW is missing; run make grow-on"
python3 -m compileall -q "$NEW/walle_guard" "$NEW/walle_grow" || fail "the program does not fit the Python of the Pi"
(cd "$NEW" && python3 -m walle_guard --help) >/dev/null || fail "the program does not start; it needs Python 3.11 or newer"

echo "== put the program in its place"
BEFORE="$(systemctl is-active walle-grow.timer)"
systemctl stop walle-grow.timer walle-grow.service 2>/dev/null
install -d -m 0700 "$ETC" "$VAR" || fail "could not create $ETC"
install -m 0600 "$NEW/settings.toml" "$ETC/settings.toml" || fail "could not write $ETC/settings.toml"
printf 'INSTANCE=%s\nPROJECT=%s\n' "$INSTANCE" "$PROJECT" >"$ETC/box.env" || fail "could not write $ETC/box.env"
for unit in grow.service grow.timer; do
  install -m 0644 "$NEW/units/$unit" "$SYSTEM/walle-$unit" || fail "could not copy $unit"
done
rm -rf "$NEW/units" "$NEW/settings.toml" "$LIB.old" || fail "could not clean up $NEW"
chmod 0755 "$NEW" || fail "could not open $NEW"
[ ! -d "$LIB" ] || mv -T "$LIB" "$LIB.old" || fail "could not put the old program aside"
mv -T "$NEW" "$LIB" || fail "could not put the program in $LIB; the old one lies in $LIB.old"
rm -rf "$LIB.old"
systemctl daemon-reload || fail "systemd does not take the units"

echo "== let walle start from your main; that takes up to twenty minutes"
(cd "$LIB" && INCUS_CONF="$VAR/incus" python3 -m walle_guard on --instance "$INSTANCE" --project "$PROJECT" \
  --settings "$ETC/settings.toml" --var "$VAR" --news "$NEWS") || {
  [ "$BEFORE" != active ] || systemctl start walle-grow.timer
  fail "the line above says why; make grow-status says how things stand"
}
systemctl enable --now walle-grow.timer || fail "the timer does not start"
echo "== the Pi looks every twenty minutes from now on"
