#!/usr/bin/env bash
# Param: none  installs the incus client on an Arch or Debian control host and refuses a running local daemon
set -euo pipefail

if command -v pacman >/dev/null; then
  sudo pacman -S --needed --noconfirm incus </dev/null
elif command -v apt-get >/dev/null; then
  sudo apt-get install -y incus-client </dev/null
else
  printf 'FAIL: no pacman or apt-get; install the incus client by hand\n' >&2
  exit 1
fi
incus --version
if command -v systemctl >/dev/null && systemctl is-active --quiet incus.service incus.socket; then
  printf 'FAIL: a local incus daemon is active; only the client is wanted\n' >&2
  exit 1
fi
printf 'OK: incus client installed, no local daemon running\n'
