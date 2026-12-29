#!/usr/bin/env bash
# Param: $1 - program as the table names it
# Param: $2 - its unit, which systemd just stopped
# Param: SERVICE_RESULT - why it stopped, set by systemd: oom-kill, or signal when only a part of it may be ended
set -uo pipefail
PROGRAM="${1:?usage: stopped.sh <program> <unit>}"
UNIT="${2:?usage: stopped.sh <program> <unit>}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="${HERE%/usr/local/lib/walle-memory}"
DIR="$ROOT/run/walle-memory"
HOUR=3600
MOST=3
SHORT=60
group="$(<"$ROOT/proc/self/cgroup")"
group="${group#0::}"
GROUP="$ROOT/sys/fs/cgroup${group%/.control}"

keep_most() {
  local up began most name number day known before file="$DIR/most/$PROGRAM"
  read -r up _ <"$ROOT/proc/uptime"
  began="$(systemctl show --value --property=ExecMainStartTimestampMonotonic "$UNIT")"
  [[ "$began" =~ ^[0-9]+$ ]] && [ "$((${up%.*} - began / 1000000))" -lt "$SHORT" ] || return 0
  read -r most <"$GROUP/memory.peak" || return 0
  while read -r name number; do
    case "$name" in active_file | inactive_file) most=$((most - number)) ;; esac
  done <"$GROUP/memory.stat"
  most=$((most >> 20))
  day=$((EPOCHSECONDS / 86400))
  [ ! -s "$file" ] || read -r _ known before <"$file"
  [ "${known:-}" != "$day" ] || [ "$most" -gt "$before" ] || return 0
  install -d -m 0755 "$DIR/most" && printf '%s %s %s\n' "$PROGRAM" "$day" "$most" >"$file"
}

too_much() {
  local name number
  [ "$SERVICE_RESULT" != oom-kill ] || return 0
  [ "$SERVICE_RESULT" = signal ] || return 1
  while read -r name number; do
    [ "$name" != oom_kill ] || [ "$number" -eq 0 ] || return 0
  done <"$GROUP/memory.events"
  return 1
}

wanted() {
  local state job
  state="$(systemctl show --value --property=ActiveState "$1")"
  job="$(systemctl show --value --property=Job "$1")"
  [[ "$state" != inactive && "$state" != failed ]] || [[ "$job" =~ ^[1-9] ]]
}

comes_back() {
  [ "$(systemctl show --value --property=Restart "$UNIT")" = no ] || return 0
  [ -z "$(systemctl show --value --property=RestartForceExitStatus "$UNIT")" ] || return 0
  if [ -n "$(systemctl show --value --property=TriggeredBy "$UNIT")" ]; then echo " later"; else echo " restart"; fi
}

is_guard() {
  awk -F '\t' -v program="$PROGRAM" '$2 == program && $10 == "yes" { found = 1 } END { exit !found }' "$HERE/table.tsv"
}

keep_most
too_much || exit 0

install -d -m 0755 "$DIR/off" "$DIR/shut" || exit 1
touch "$DIR/stops" || exit 1
read -r now _ <"$ROOT/proc/uptime"
count=1
while read -r at _ program _; do
  if [ "$program" = "$PROGRAM" ] && [ "${at%.*}" -gt "$((${now%.*} - HOUR))" ]; then
    count=$((count + 1))
  fi
done <"$DIR/stops"
[ "$count" -le "$MOST" ] || ! is_guard || exit 0
printf '%s %s %s%s\n' "$now" "$count" "$PROGRAM" "$(comes_back)" >>"$DIR/stops"
[ "$count" -ge "$MOST" ] || exit 0
! is_guard || exit 0
[ "$(systemctl show --value --property=Transient "$UNIT")" != yes ] || exit 0

read -ra units <<<"$(systemctl show --value --property=TriggeredBy "$UNIT")"
[ "${#units[@]}" -gt 0 ] || units=("$UNIT")
read -ra needing <<<"$(systemctl show --value --property=RequiredBy "$UNIT")"
for other in "${needing[@]}"; do
  if wanted "$other"; then units+=("$other"); fi
done
printf '%s\n' "$PROGRAM" >"$DIR/shut/$UNIT" || exit 1
touch "$DIR/off/$PROGRAM" || exit 1
for unit in "${units[@]}"; do
  grep -qxF -- "$unit" "$DIR/off/$PROGRAM" || printf '%s\n' "$unit" >>"$DIR/off/$PROGRAM"
done
systemctl --no-block stop "$UNIT" "${units[@]}"
