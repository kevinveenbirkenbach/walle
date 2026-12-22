#!/usr/bin/env bash
# Param: $1 - seconds to count the packets the voice service sends
set -uo pipefail

seconds="${1:?usage: sudo make voice-packets SECONDS=<seconds>}"
table=walle_voice_probe
trap 'nft delete table inet "$table" 2>/dev/null' EXIT

nft add table inet "$table" || {
  printf 'FAIL: nft cannot count packets; run this as root in the box and install nftables\n' >&2
  exit 1
}
nft add chain inet "$table" out '{ type filter hook output priority 0; }' || exit 1
nft add rule inet "$table" out meta skuid walle-voice counter || exit 1
printf 'counting for %s seconds; talk, but do not say his name\n' "$seconds"
sleep "$seconds"
nft list chain inet "$table" out | grep --only-matching 'packets [0-9]*'
