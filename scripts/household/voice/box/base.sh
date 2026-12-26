#!/usr/bin/env bash
root="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../../.." && pwd)" || exit 1
box="$root/scripts/household/voice/box"
target=/usr/local/lib/walle-voice
home=/var/lib/walle-voice
account=walle-voice
group=walle
units=/etc/systemd/system
guard=walle-mute.service

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

make_accounts() {
  local name
  for name in "$group" "$account"; do
    getent group "$name" >/dev/null || groupadd --system "$name" || fail "cannot create the group $name"
  done
  id "$account" >/dev/null 2>&1 \
    || useradd --system --gid "$account" --groups "$group" --home-dir "$home" --shell /usr/sbin/nologin "$account" \
    || fail "cannot create the user $account"
}

make_folders() {
  install -d -m 0755 "$target/scripts/household" "$home" || fail "cannot create $target"
  install -d -m 0750 -o "$account" -g "$account" "$home/keep" || fail "cannot create $home/keep"
}

copy_program() {
  rm -rf "$target/scripts/household/voice"
  cp -r "$root/scripts/household/voice" "$target/scripts/household/voice" || fail "cannot copy the program to $target"
  chmod -R u=rwX,go=rX "$target" || fail "cannot open $target for reading"
  install -m 0755 "$box/command.sh" /usr/local/bin/walle-voice || fail "cannot install the walle-voice command"
  install -m 0644 "$box/tmpfiles.conf" /etc/tmpfiles.d/walle.conf || fail "cannot install /etc/tmpfiles.d/walle.conf"
}

install_guard() {
  install -m 0644 "$box/guard.service" "$units/$guard" || fail "cannot install $guard"
}

start_guard() {
  systemd-tmpfiles --create /etc/tmpfiles.d/walle.conf || fail "cannot create /run/walle"
  systemctl enable "$guard" || fail "cannot enable $guard"
  systemctl restart "$guard" || fail "$guard did not start; read journalctl -u $guard"
}
