#!/usr/bin/env bash
# Env: BOX - name of walle's box
# Env: PROJECT - its Incus project
set -euo pipefail
TUNNEL=wg-provider
FRESH=180

last="$(wg show "$TUNNEL" latest-handshakes | sort -k2,2n | tail -n1 | cut -f2)"
[ -n "$last" ] || exit 0
now="$(date +%s)"
if ((now - last < FRESH)); then
  incus exec "$BOX" --project "$PROJECT" -- touch /run/walle-vpn </dev/null
fi
