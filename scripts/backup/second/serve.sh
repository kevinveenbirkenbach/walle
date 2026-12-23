#!/usr/bin/env bash
# Param: SSH_ORIGINAL_COMMAND - what the Pi asks for: months, room, check <month> or month <month>; sshd sets it
set -uo pipefail
umask 077
STORE="$HOME/walle-copies"
FULL=95
NO_ROOM="the disk of this server is nearly full, or df cannot tell, so it takes no new copy"
USAGE="the Pi may only ask for months, room, check <month> or month <month>"

fail() {
  printf 'FAIL: %s\n' "$1" >&2
  exit 1
}

months() {
  local config
  for config in "$STORE"/[0-9][0-9][0-9][0-9]-[0-9][0-9]/config; do
    [ ! -f "$config" ] || basename "$(dirname "$config")"
  done
}

check() {
  local sum file
  cd "$STORE/$1" 2>/dev/null || fail "no month $1"
  find data index keys snapshots -type f -regextype posix-extended -regex '.*/[0-9a-f]{64}' -print0 |
    xargs -0 -r sha256sum | while read -r sum file; do
    [ "$sum" = "$(basename "$file")" ] || printf '%s\n' "$file"
  done || fail "could not read back the copies of $1"
}

room() {
  local used
  used="$(df --output=pcent,ipcent "$STORE" | tail -n 1 | grep -oE '[0-9]+' | sort -n | tail -n 1)"
  [ -n "$used" ] && [ "$used" -lt "$FULL" ]
}

prepare() {
  if [ "$1" != "$(date +%Y-%m)" ]; then
    [ -f "$STORE/$1/config" ] || fail "the Pi may only open the current month, not $1"
    chmod -R a-w "$STORE/$1" || fail "could not close the month $1"
  elif ! room; then
    [ -f "$STORE/$1/config" ] || fail "$NO_ROOM"
    chmod -R a-w "$STORE/$1" || fail "could not close the month $1"
  elif [ -f "$STORE/$1/config" ]; then
    # Exception: a clock that was ahead for a moment has closed the month too early.
    [ -z "$(find "$STORE/$1" -type d ! -name keys ! -perm -200 -print -quit)" ] || chmod -R u+w "$STORE/$1" ||
      fail "could not open the month $1"
    chmod a-w "$STORE/$1/keys" || fail "could not close the keys of $1"
  else
    [ -z "$(find "$STORE/$1/snapshots" "$STORE/$1/data" -type f -print -quit 2>/dev/null)" ] ||
      fail "$1 holds copies and no config"
    # Exception: a first run that was cut off leaves a key without a config, and restic never starts over by itself.
    rm -rf -- "${STORE:?}/$1"
    mkdir -p "$STORE/$1" || fail "could not create the month $1"
  fi
}

serve() {
  prepare "$1"
  while sleep 5 && kill -0 "$$"; do
    room || kill "$$"
  done </dev/null >/dev/null 2>&1 &
  # Exception: exec keeps the process number, so the loop above watches rclone.
  exec rclone serve restic --stdio --append-only "$STORE/$1"
}

command -v rclone >/dev/null || fail "rclone is not installed on this server"
read -r verb month _ <<<"${SSH_ORIGINAL_COMMAND:-}"
if [ "$verb" = months ]; then
  months
  exit
fi
if [ "$verb" = room ]; then
  room || fail "$NO_ROOM"
  exit
fi
[[ "$month" =~ ^[0-9]{4}-[0-9]{2}$ ]] || fail "$USAGE"
case "$verb" in
  check) check "$month" ;;
  month) serve "$month" ;;
  *) fail "$USAGE" ;;
esac
