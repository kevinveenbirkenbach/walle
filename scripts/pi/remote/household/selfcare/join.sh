#!/usr/bin/env bash
# Param: $1 - Incus instance walle lives in, passed by run.sh
# Param: $2 - Incus project of that instance, passed by run.sh
set -uo pipefail
echo "== leave the first sign of life on the second machine"
if ! systemctl start walle-sign.service; then
  journalctl -u walle-sign.service -n 8 --no-pager -o cat
  echo "FAIL: the second machine did not take the sign; check target and port in pi.toml"
  exit 1
fi
systemctl enable --now walle-sign.timer || exit 1
echo "OK: a sign of life every five minutes"
