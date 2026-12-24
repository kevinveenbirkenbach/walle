#!/usr/bin/env bash
# Param: $1 - root folder to install into, / for the box itself
set -uo pipefail
umask 022

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

settings() {
  if [ -e "$etc/$2" ]; then
    printf 'kept %s\n' "$etc/$2"
    return 0
  fi
  install -m 0600 "$1" "$etc/$2" || fail "cannot write $etc/$2"
  printf 'new %s, fill it in\n' "$etc/$2"
}

[ "$#" -eq 1 ] || fail "usage: install.sh <root folder>, / for the box itself"
[ -d "$1" ] || fail "the root folder $1 does not exist"
python3 -I -c 'import tomllib' || fail "Python 3.11 or newer is needed"
root="${1%/}"
home="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
lib="$root/usr/local/lib/walle"
bin="$root/usr/local/bin"
etc="$root/etc/walle"
units="$root/etc/systemd/system"

install -d -m 0755 "$lib" "$bin" || fail "cannot make $lib and $bin"
install -d -m 0755 "$etc" "$root/etc/tmpfiles.d" || fail "cannot make $etc and $root/etc/tmpfiles.d"
install -d -m 0755 "$units/sysinit.target.wants" "$units/sockets.target.wants" || fail "cannot make $units"
[ -n "$root" ] || groupadd --system --force walle-orders || fail "cannot make the group walle-orders"
for package in daily-life/walle_common daily-life/daily_life daily-life/walle_orders walle-privacy-switch/walle_guest; do
  target="$lib/$(basename "$package")"
  rm -rf "$target" || fail "cannot replace $target"
  install -d -m 0755 "$target" || fail "cannot make $target"
  install -m 0644 "$home/$package"/*.py "$target/" || fail "cannot copy $package"
done
install -m 0755 "$home/daily-life/run.sh" "$home/daily-life/attach.sh" "$lib/" || fail "cannot copy run.sh and attach.sh"
install -m 0644 "$home/daily-life/post.sh" "$lib/" || fail "cannot copy post.sh"
for name in daily-life walle-guest; do
  ln -sfn ../lib/walle/run.sh "$bin/$name" || fail "cannot link $bin/$name"
done
install -m 0644 "$home/walle-privacy-switch/walle-guest.service" "$units/" || fail "cannot copy walle-guest.service"
ln -sfn ../walle-guest.service "$units/sysinit.target.wants/walle-guest.service" || fail "cannot switch on walle-guest.service"
install -m 0644 "$home/daily-life/orders.socket" "$units/walle-orders.socket" || fail "cannot copy walle-orders.socket"
install -m 0644 "$home/daily-life/orders@.service" "$units/walle-orders@.service" || fail "cannot copy walle-orders@.service"
ln -sfn ../walle-orders.socket "$units/sockets.target.wants/walle-orders.socket" || fail "cannot switch on walle-orders.socket"
[ -n "$root" ] || systemctl daemon-reload || fail "systemd does not read the new units"
[ -n "$root" ] || systemctl restart walle-orders.socket || fail "walle-orders.socket does not start"
settings "$home/daily-life/config.example.toml" daily-life.toml
settings "$home/daily-life/env.example" daily-life.env
settings "$home/walle-privacy-switch/guest.example.toml" walle-guest.toml
printf 'OK: daily-life, walle-guest and walle-orders installed\n'
