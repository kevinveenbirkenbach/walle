#!/usr/bin/env bash
set -euo pipefail
for device in /sys/class/net/*; do
  echo "net ${device##*/}"
done
while read -r _ _ _ _ target _; do
  echo "mount $target"
done </proc/self/mountinfo
while read -r folder; do
  if (: >"$folder/trace") 2>/dev/null; then
    echo "writes $(stat --file-system --format=%T "$folder")"
  fi
done < <(find / \( -path /proc -o -path /sys \) -prune -o -type d -print 2>/dev/null)
if [[ -d /order ]]; then
  find /order -type f -printf 'order %P\n'
fi
sed -nE 's/^(Uid|CapEff|CapBnd|NoNewPrivs):\s+(\S+).*/\1 \2/p' /proc/self/status
