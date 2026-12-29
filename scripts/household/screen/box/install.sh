#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - users that may switch the screen without sudo, joined by commas, or the word none; each joins the group walle-screen

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

members="${1:?pass the users that may switch the screen, or none, for example: make screen-install SCREEN_USERS=walle-voice}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)" || fail "cannot find the checkout above ${BASH_SOURCE[0]}"
box="$root/scripts/household/screen/box"
target=/usr/local/lib/walle-screen
settings=/etc/walle/screen.env
home=/var/lib/walle-screen
account=walle-screen

[ "$(id -u)" -eq 0 ] || fail "run this as root inside the box: sudo make screen-install SCREEN_USERS=$members"
names=()
[ "$members" = none ] || IFS=, read -r -a names <<<"$members"
for name in "${names[@]}"; do
  id "$name" >/dev/null 2>&1 || fail "user $name does not exist; install its topic first or pass none"
done

apt-get install -y --no-install-recommends cage chromium v4l-utils grim wtype fonts-dejavu-core python3 \
  || fail "apt-get could not install the kiosk packages; read its output above"

getent group "$account" >/dev/null || groupadd --system "$account" || fail "cannot create the group $account"
if id "$account" >/dev/null 2>&1; then
  usermod -G "" "$account" || fail "cannot take the user $account out of the groups of an earlier install"
else
  useradd --system --gid "$account" --home-dir "$home" --shell /usr/sbin/nologin "$account" \
    || fail "cannot create the user $account"
fi
for name in "${names[@]}"; do
  usermod -aG "$account" "$name" || fail "cannot add $name to the group $account"
done

install -d -m 0755 "$target/scripts/household/screen/kiosk" "$target/scripts/household/screen/box" "$target/inner/screen" /etc/walle \
  || fail "cannot create $target"
install -m 0644 /dev/null "$target/scripts/__init__.py" || fail "cannot mark $target/scripts as a package"
install -m 0644 "$root"/scripts/household/screen/*.py "$target/scripts/household/screen/" || fail "cannot copy the screen package"
install -m 0644 "$root"/scripts/household/screen/kiosk/*.py "$target/scripts/household/screen/kiosk/" || fail "cannot copy the kiosk package"
install -m 0644 "$box/kiosk.sh" "$target/scripts/household/screen/box/" || fail "cannot copy kiosk.sh"
install -m 0644 "$root"/inner/screen/* "$target/inner/screen/" || fail "cannot copy the page"
find "$target" -depth -type d -name __pycache__ -exec rm -rf {} + || fail "cannot remove old bytecode below $target"
chown -R root:root "$target" || fail "cannot give $target to root"
chmod -R go-w "$target" || fail "cannot close $target to other users"
install -m 0755 "$box/command.sh" /usr/local/bin/walle-screen || fail "cannot install the walle-screen command"
install -m 0644 "$box/director.service" /etc/systemd/system/walle-screen.service || fail "cannot install walle-screen.service"
install -m 0644 "$box/kiosk.service" /etc/systemd/system/walle-screen-kiosk.service || fail "cannot install walle-screen-kiosk.service"
if [ ! -e "$settings" ]; then
  install -m 0644 "$box/screen.env.example" "$settings" || fail "cannot write $settings"
  printf 'NEXT: fill in %s, at least SCREEN_FILMS_URL and SCREEN_GAMES_URL\n' "$settings"
fi

systemctl daemon-reload || fail "systemctl daemon-reload failed"
systemctl enable walle-screen.service || fail "cannot enable walle-screen.service"
systemctl restart walle-screen.service || fail "walle-screen.service did not start; read journalctl -u walle-screen.service. Did walle write that it stays off? Then run make start-program PROGRAM=walle-screen first"
printf 'OK: the screen is installed; root and the group %s may switch it, new members after their next start\n' "$account"
