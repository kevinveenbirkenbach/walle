#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in
# Param: $2 - Incus project of that instance
set -uo pipefail
umask 022
INSTANCE="$1"
PROJECT="$2"
NEW=/usr/local/lib/walle-selfcare.new
LIB=/usr/local/lib/walle-selfcare
ETC=/etc/walle-selfcare
VAR=/var/lib/walle-selfcare
SYSTEM=/etc/systemd/system
UNITS=(watch.service watch.timer sign.service sign.timer goodbye.service)
PLACES=("$LIB" "$ETC/pi.toml" "$ETC/token" "$ETC/box.env" "${UNITS[@]/#/$SYSTEM/walle-}")
STAGE="$NEW"

fail() {
  printf 'FAIL: %s\n' "$*"
  exit 1
}

selfcare() {
  (cd "$NEW" && INCUS_CONF="$VAR/incus" python3 -m walle_selfcare "$1" --root / --instance "$INSTANCE" --project "$PROJECT" --etc "$NEW/etc" --var "$VAR" 2>&1)
}

# shellcheck source-path=SCRIPTDIR source=../../../../household/selfcare/swap.sh
. "$NEW/swap.sh" || fail "$NEW/swap.sh is missing; run make setup-selfcare"
python3 -c 'import tomllib' || fail "Python 3.11 or newer is needed on the Pi"
command -v ssh-keygen >/dev/null || fail "ssh-keygen is not installed on the Pi"
[ -s "$NEW/pi.toml" ] || fail "$NEW/pi.toml is missing; run make setup-selfcare"
install -d -m 0700 "$ETC" "$VAR" "$NEW/etc" || fail "could not create $ETC"

echo "== make the keys that may only leave a sign"
[ -s "$ETC/sign_key" ] || ssh-keygen -q -t ed25519 -N '' -C walle-sign -f "$ETC/sign_key" || fail "could not make $ETC/sign_key"
if command -v dropbearkey >/dev/null; then
  install -d -m 0700 "$ETC/locked" || fail "could not create $ETC/locked"
  [ -s "$ETC/locked/key" ] || dropbearkey -t ed25519 -f "$ETC/locked/key" >/dev/null 2>&1 || fail "could not make $ETC/locked/key"
  dropbearkey -y -f "$ETC/locked/key" | grep '^ssh-' >"$ETC/locked_key.pub" || fail "could not read $ETC/locked/key"
fi

echo "== keep the system log over a restart, make why reads it"
install -d -m 0755 /etc/systemd/journald.conf.d /var/log/journal || fail "could not create /var/log/journal"
printf '[Journal]\nStorage=persistent\nSystemMaxUse=500M\n' >/etc/systemd/journald.conf.d/90-walle-selfcare.conf || fail "could not write the journal setting"
systemctl restart systemd-journald || fail "the system log does not start again"
journalctl --flush || fail "the system log does not reach the disk"

echo "== check settings, sensors, tools and names, and send one test message; the old watcher still runs"
[ -s "$NEW/token" ] || cp "$ETC/token" "$NEW/token" 2>/dev/null || fail "$ETC/token is missing; run make setup-selfcare again and paste the token"
for file in "$NEW/pi.toml" "$NEW/token" "$ETC/sign_key"; do
  install -m 0600 "$file" "$NEW/etc/" || fail "could not copy $file"
done
python3 -m compileall -q "$NEW/walle_selfcare" || fail "the program does not fit the Python of the Pi"
selfcare check || fail "the check above names what is missing; nothing was changed"

echo "== put the new program beside the old one, which still runs"
rm -rf "${PLACES[@]/%/.next}"
install -d -m 0755 "$LIB.next" || fail "could not create $LIB.next"
cp -Rp "$NEW/walle_selfcare" "$NEW/boot" "$LIB.next/" || fail "could not copy the program beside $LIB"
chmod -R u=rwX,go=rX "$LIB.next" || fail "could not open $LIB.next for reading"
for file in pi.toml token; do
  install -m 0600 "$NEW/etc/$file" "$ETC/$file.next" || fail "could not copy $file"
done
printf 'INSTANCE=%s\nPROJECT=%s\n' "$INSTANCE" "$PROJECT" >"$ETC/box.env.next" || fail "could not write $ETC/box.env.next"
for unit in "${UNITS[@]}"; do
  install -m 0644 "$NEW/units/$unit" "$SYSTEM/walle-$unit.next" || fail "could not copy $unit"
done

echo "== stop the old watcher and wake what it paused"
remember walle-goodbye.service walle-watch.timer walle-sign.timer
systemctl stop walle-watch.timer walle-watch.service 2>/dev/null
if [ -f "$VAR/values.db" ]; then
  selfcare release || fail "something he paused is still paused; look with make diagnose-containers"
fi

echo "== put the new program in its place"
swap || fail "could not put the new program in its place"
systemctl daemon-reload || fail "systemd does not take the units"

echo "== give each program its memory limit and switch the limits on in the start options"
(cd "$LIB" && INCUS_CONF="$VAR/incus" python3 -m walle_selfcare limits-on --root / --instance "$INSTANCE" --project "$PROJECT" --etc "$ETC" --var "$VAR" 2>&1) ||
  fail "the memory limits are not switched on, but some programs may have theirs already; the line above says why. Run make setup-selfcare again after that"

echo "== start the timers"
systemctl enable --now walle-goodbye.service walle-watch.timer || fail "the timers do not start. The memory limits stay switched on. Next step: run make setup-selfcare again"
systemctl start walle-watch.service || fail "the first run failed; read journalctl -u walle-watch.service. The memory limits stay switched on. Next step: run make setup-selfcare again"
if [ -s "$ETC/known_hosts" ]; then
  systemctl enable --now walle-sign.timer || fail "the sign of life does not start"
fi
DONE=yes
systemctl list-timers 'walle-*' --no-pager
echo "OK: the watcher runs every minute"
