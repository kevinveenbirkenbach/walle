#!/usr/bin/env bash
set -uo pipefail
data=/opt/data
trap 'exit 0' TERM

install -m 0755 /hermes_stub.sh /usr/local/bin/hermes
rm -f /opt/health
bash /loader.sh || exit 1
mkdir -p "$data/plugins/infinito-vault"
cp /vault.py "$data/plugins/infinito-vault/__init__.py"
printf '{"gateway_state": "running", "active_agents": 0}\n' >"$data/gateway_state.json"
if grep -rqw BROKEN "$data/skills/charter"; then echo unhealthy; else echo healthy; fi >/opt/health

while :; do
  if grep -qx on /opt/job 2>/dev/null; then bash "$data/scripts/skill-grow.sh"; fi
  sleep 1
done
