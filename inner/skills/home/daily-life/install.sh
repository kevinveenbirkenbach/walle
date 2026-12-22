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
install -d -m 0755 "$etc" "$units/sysinit.target.wants" || fail "cannot make $etc and $units"
for package in daily-life/daily_life guest-mode/walle_guest; do
  target="$lib/$(basename "$package")"
  rm -rf "$target" || fail "cannot replace $target"
  install -d -m 0755 "$target" || fail "cannot make $target"
  install -m 0644 "$home/$package"/*.py "$target/" || fail "cannot copy $package"
done
install -m 0644 "$home/daily-life/walle_common.py" "$lib/" || fail "cannot copy walle_common.py"
install -m 0755 "$home/daily-life/run.sh" "$home/daily-life/attach.sh" "$lib/" || fail "cannot copy run.sh and attach.sh"
for name in daily-life walle-guest; do
  ln -sfn ../lib/walle/run.sh "$bin/$name" || fail "cannot link $bin/$name"
done
install -m 0644 "$home/guest-mode/walle-guest.service" "$units/" || fail "cannot copy walle-guest.service"
ln -sfn ../walle-guest.service "$units/sysinit.target.wants/walle-guest.service" || fail "cannot switch on walle-guest.service"
[ -n "$root" ] || systemctl daemon-reload || fail "systemd does not read the new unit"
settings "$home/daily-life/config.example.toml" daily-life.toml
settings "$home/daily-life/env.example" daily-life.env
settings "$home/guest-mode/guest.example.toml" walle-guest.toml
printf 'OK: daily-life and walle-guest installed\n'
