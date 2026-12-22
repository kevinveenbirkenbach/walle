#!/usr/bin/env bash
set -uo pipefail
# Param: $1 - user that may switch the screen without sudo; it joins the group walle-screen

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

member="${1:?pass the user that may switch the screen, for example: make screen-install SCREEN_USER=<user>}"
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)" || fail "cannot find the checkout above ${BASH_SOURCE[0]}"
box="$root/scripts/screen/box"
target=/usr/local/lib/walle-screen
settings=/etc/walle/screen.env
home=/var/lib/walle-screen
account=walle-screen

[ "$(id -u)" -eq 0 ] || fail "run this as root inside the box: sudo make screen-install SCREEN_USER=$member"
id "$member" >/dev/null 2>&1 || fail "user $member does not exist; pass an existing user"

apt-get install -y --no-install-recommends cage chromium v4l-utils grim fonts-dejavu-core python3 \
  || fail "apt-get could not install the kiosk packages; read its output above"

getent group "$account" >/dev/null || groupadd --system "$account" || fail "cannot create the group $account"
id "$account" >/dev/null 2>&1 \
  || useradd --system --gid "$account" --groups video,render,audio --home-dir "$home" --shell /usr/sbin/nologin "$account" \
  || fail "cannot create the user $account"
usermod -aG "$account" "$member" || fail "cannot add $member to the group $account"

install -d -m 0755 "$target/scripts/screen/kiosk" "$target/scripts/screen/box" "$target/inner/screen" /etc/walle \
  || fail "cannot create $target"
install -d -m 0750 -o "$account" -g "$account" "$home" "$home/profile" "$home/photos" || fail "cannot create $home"
install -m 0644 /dev/null "$target/scripts/__init__.py" || fail "cannot mark $target/scripts as a package"
install -m 0644 "$root"/scripts/screen/*.py "$target/scripts/screen/" || fail "cannot copy the screen package"
install -m 0644 "$root"/scripts/screen/kiosk/*.py "$target/scripts/screen/kiosk/" || fail "cannot copy the kiosk package"
install -m 0644 "$box/kiosk.sh" "$target/scripts/screen/box/" || fail "cannot copy kiosk.sh"
install -m 0644 "$root"/inner/screen/* "$target/inner/screen/" || fail "cannot copy the page"
install -m 0755 "$box/command.sh" /usr/local/bin/walle-screen || fail "cannot install the walle-screen command"
install -m 0644 "$box/director.service" /etc/systemd/system/walle-screen.service || fail "cannot install walle-screen.service"
install -m 0644 "$box/kiosk.service" /etc/systemd/system/walle-screen-kiosk.service || fail "cannot install walle-screen-kiosk.service"
if [ ! -e "$settings" ]; then
  install -m 0644 "$box/screen.env.example" "$settings" || fail "cannot write $settings"
  printf 'NEXT: fill in %s, at least SCREEN_FILMS_URL and SCREEN_GAMES_URL\n' "$settings"
fi

systemctl daemon-reload || fail "systemctl daemon-reload failed"
systemctl enable walle-screen.service || fail "cannot enable walle-screen.service"
systemctl restart walle-screen.service || fail "walle-screen.service did not start; read journalctl -u walle-screen.service"
printf 'OK: the screen is installed; %s may switch it after the next login\n' "$member"
