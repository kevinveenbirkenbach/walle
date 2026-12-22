#!/usr/bin/env bash
set -uo pipefail

printf 'memory of the Pi\n'
awk '/^(MemTotal|MemAvailable|SwapTotal|SwapFree):/ { printf "  %-14s %6d MiB\n", $1, $2 / 1024 }' /proc/meminfo
printf 'memory of each box: now, highest since its start, limit\n'
for folder in /sys/fs/cgroup/lxc.payload.*; do
  [ -d "$folder" ] || continue
  now="$(<"$folder/memory.current")"
  peak="$(cat "$folder/memory.peak" 2>/dev/null)"
  limit="$(<"$folder/memory.max")"
  cache="$(awk '$1 == "inactive_file" { print $2 }' "$folder/memory.stat")"
  printf '  %-28s %6d MiB without file cache %6d MiB, highest %6d MiB, limit %s MiB\n' "${folder##*/lxc.payload.}" \
    "$((now / 1048576))" "$(((now - cache) / 1048576))" "$((${peak:-0} / 1048576))" \
    "$([ "$limit" = max ] && echo none || echo "$((limit / 1048576))")"
done
