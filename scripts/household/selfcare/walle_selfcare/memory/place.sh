#!/usr/bin/env bash
# Param: $1 - place in the table whose limits this system gets: pi, box or home; none takes every limit out again
set -uo pipefail
PLACE="${1:?usage: place.sh pi|box|home|none}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LIB=/usr/local/lib/walle-memory
SYSTEM="${HERE%"$LIB"}/etc/systemd/system"
SET="${HERE%"$LIB"}/run/systemd/system.control"
SHUT="${HERE%"$LIB"}/run/walle-memory/shut"
NAME=90-walle-memory.conf
FIRST_THAT_RESTARTS_ONESHOTS=256

fail() {
  printf 'FAIL: %s\n' "$*" >&2
  exit 1
}

service() {
  printf '[Unit]\nAssertPathExists=!/run/walle-memory/shut/%%n\n'
  printf '[Service]\nMemoryMax=%sM\nMemorySwapMax=0\n' "$2"
  if [ "$4" = part ]; then echo OOMPolicy=continue; else echo OOMPolicy=kill; fi
  [ "$4" = call ] || [ "$release" -lt "$FIRST_THAT_RESTARTS_ONESHOTS" ] || echo RestartForceExitStatus=SIGKILL
  [ "$3" != group ] || echo Slice=walle.slice
  printf 'ExecStopPost=-+/bin/bash %s/stopped.sh %s %%n\n' "$LIB" "$1"
}

is_limited() {
  [ -e "$SYSTEM/$1" ] && grep -q '^MemoryMax=' "$SYSTEM/$1"
}

running() {
  local unit="$1" most="$2" swap="$3" name
  unit="${unit/%@.service/@*.service}"
  unit="${unit/%-.service/-*.service}"
  while read -r name _; do
    systemctl set-property --runtime "$name" "MemoryMax=$most" "MemorySwapMax=$swap" ||
      ! systemctl --quiet is-active "$name" || return 1
    rm -f "$SET/$name.d/50-MemoryMax.conf" "$SET/$name.d/50-MemorySwapMax.conf" || return 1
  done < <(systemctl list-units --plain --no-legend --state=activating,active "$unit")
}

read -r _ release _ <<<"$(systemctl --version)"
[[ "$release" =~ ^[0-9]+$ ]] || fail "systemctl does not say which release of systemd runs here"
fresh="$(mktemp -d)" || fail "could not make a folder for the limits"
trap 'rm -rf "$fresh"' EXIT
while IFS=$'\t' read -r kind program place importance limit _ ends _; do
  if [ "$PLACE" = none ] && [ "$kind" = service ] && is_limited "$program.service"; then
    printf '[Service]\nMemoryMax=infinity\nMemorySwapMax=infinity\n' >"$fresh/$program.service.d" || fail "could not take the limit of $program away"
  fi
  [ "$place" = "$PLACE" ] || continue
  case "$kind" in
    group) printf '[Slice]\nMemoryMax=%sM\nMemorySwapMax=0\n' "$limit" >"$fresh/$program.d" ;;
    service) service "$program" "$limit" "$importance" "$ends" >"$fresh/$program.service.d" ;;
  esac || fail "could not write the limit of $program"
done <"$HERE/table.tsv"

for old in "$SYSTEM"/*.d/"$NAME"; do
  folder="$(basename "$(dirname "$old")")"
  if [ -e "$old" ] && [ ! -e "$fresh/$folder" ]; then
    rm -f "$old" || fail "could not take $old away"
    rmdir --ignore-fail-on-non-empty "$SYSTEM/$folder"
    running "${folder%.d}" infinity infinity || fail "${folder%.d} keeps its old limit until it starts again"
  fi
done
for new in "$fresh"/*.d; do
  [ -e "$new" ] || continue
  target="$SYSTEM/${new##*/}/$NAME"
  install -D -m 0644 "$new" "$target" || fail "could not write $target"
  most="$(sed -n 's/^MemoryMax=//p' "$new")"
  swap="$(sed -n 's/^MemorySwapMax=//p' "$new")"
  running "$(basename "$new" .d)" "$most" "$swap" || fail "$(basename "$new" .d) keeps its old limit until it starts again"
done
systemctl daemon-reload || fail "systemd does not take the limits"
rm -rf "$SHUT" || fail "what stays off cannot be started, because $SHUT is still there"
